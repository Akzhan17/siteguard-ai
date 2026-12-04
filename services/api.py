"""Private image and recorded-video API. Run one worker for the in-memory job queue."""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from hmac import compare_digest
from hashlib import sha256
import io
import json
from contextvars import ContextVar
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from threading import Lock, BoundedSemaphore
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from scripts.fetch_model import MODEL_NAME, REVISION
from src.zones import draw_zone, parse_polygon, zone_incident, zone_workers
from services.uploads import read_upload
from services.video import inspect_video
from src.evidence import save_evidence
from src.images import ImageError, MAX_MB, decode_image
from src.inspection import inspect_image
from src.model_loader import ModelError
from src.platform_store import Workspace

authorized_scope = ContextVar("authorized_scope", default="local")
image_slots = BoundedSemaphore(2)
video_upload_slots = BoundedSemaphore(1)
VIDEO_LIMIT = 48_000_000


@asynccontextmanager
async def lifespan(app):
    with TemporaryDirectory(prefix="qorgan-video-") as root, ThreadPoolExecutor(max_workers=1) as pool:
        app.state.directory = Path(root)
        app.state.pool = pool
        app.state.jobs = {}
        app.state.lock = Lock()
        yield


app = FastAPI(title="Qorgan-AI Processing Service", version="1.0", lifespan=lifespan)
origins = [origin.strip() for origin in os.getenv("QORGAN_CORS_ORIGINS", "").split(",") if origin.strip().startswith("https://")
           and "*" not in origin]
if origins:
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"],
                       allow_headers=["Authorization", "Content-Type"])


@app.middleware("http")
async def private_responses(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "private, no-store"
    return response


async def authorize(request: Request):
    key = os.getenv("QORGAN_API_KEY", "")
    authorization = request.headers.get("Authorization", "")
    try:
        tokens = json.loads(os.getenv("QORGAN_WORKSPACE_TOKENS", "{}"))
        if not isinstance(tokens, dict) or any(not isinstance(k, str) or not k or
                not isinstance(v, str) or not v for k, v in tokens.items()):
            raise ValueError
        if key:
            tokens["local"] = key
        if not tokens or len(set(tokens.values())) != len(tokens):
            raise ValueError
    except ValueError:
        raise HTTPException(503, "Private inference has not been configured.") from None
    if authorization.startswith("Bearer "):
        for scope, token in tokens.items():
            if compare_digest(authorization[7:].encode(), token.encode()):
                authorized_scope.set(scope)
                return
    raise HTTPException(401, "Authentication required.", headers={"WWW-Authenticate": "Bearer"})


def clean_name(filename):
    return filename.replace(chr(92), "/").rsplit("/", 1)[-1][:160]


def workspace():
    return Workspace(authorized_scope.get())


def check_project(project_id, store):
    if project_id and not store.get("project", project_id):
        raise HTTPException(404, "Project not found in this workspace.")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/v1/models", dependencies=[Depends(authorize)])
def models():
    return [{"name": MODEL_NAME, "revision": REVISION, "architecture": "YOLOv8s", "modes": ["PPE", "PPE + Danger zone"]}]


@app.get("/api/v1/operations", dependencies=[Depends(authorize)])
def operations():
    store = workspace()
    return {"live_events": store.records("live-event")[:12], "incidents": store.incidents()[:12], "equipment": store.records("equipment-assessment")[:12],
            "projects": [{"id": row["id"], "name": row["name"]} for row in store.records("project")],
            "notifications": [{"status": entry["status"], "at": entry["created_at"]}
                              for entry in store.records("notification")[:12]]}


@app.post("/api/v1/inspect/image", dependencies=[Depends(authorize)])
async def image_inspection(request: Request, filename: str = "inspection.jpg",
                           threshold: float = Query(0.35, ge=0.10, le=0.90), persist: bool = False,
                           project_id: str | None = None, zone: str | None = Query(None, max_length=300),
                           feed: str | None = Query(None, pattern=r"^[a-f0-9-]{36}$"),
                           cooldown: int = Query(30, ge=2, le=3600), locale: str = Query("en", pattern="^(kk|ru|en)$")):
    try:
        polygon = parse_polygon(zone) if zone else None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    if not image_slots.acquire(blocking=False):
        raise HTTPException(429, "Image processing is busy.")
    try:
        data = await read_upload(request, MAX_MB * 1024 * 1024, {"image/jpeg", "image/png"})
    except BaseException:
        image_slots.release()
        raise
    def process():
        store = workspace() if project_id or persist or feed else None
        if store is not None:
            check_project(project_id, store)
        image = decode_image(data)
        report, annotated = inspect_image(image, clean_name(filename), threshold, locale)
        occupied = []
        if polygon:
            workers = zone_workers(report, polygon)
            occupied = [worker for worker in workers if worker["inside"]]
            report["zone_observations"] = occupied
            annotated = draw_zone(annotated, polygon, workers, locale=locale)
        buffer = io.BytesIO()
        annotated.save(buffer, "PNG")
        png = buffer.getvalue()
        if feed:
            from src.live_events import record_observations
            record_observations(store, feed, report, polygon, cooldown, project_id=project_id)
        if persist:
            reference = sha256(data + repr((project_id, threshold, polygon)).encode()).hexdigest()
            report["inspection_id"] = reference[:32]
            report.update(project_id=project_id, source_type="Operator camera capture")
            saved = store.get_inspection(report["inspection_id"])
            if saved is None:
                original = io.BytesIO()
                image.save(original, "PNG")
                report["original_key"] = save_evidence(original.getvalue(), "image/png", ".png")
                report["annotated_key"] = save_evidence(png, "image/png", ".png")
                if occupied:
                    incident = zone_incident(report, polygon, occupied)
                    incident.update(review_status="Pending Review", project_id=project_id,
                                    evidence_key=report["annotated_key"])
                    store.record_incident(report, incident)
                else:
                    store.save(report)
            else:
                report = saved
        return {"report": report, "annotated_png": base64.b64encode(png).decode("ascii")}
    try:
        return await run_in_threadpool(process)
    except ImageError as error:
        raise HTTPException(422, str(error)) from None
    except ModelError as error:
        raise HTTPException(503, str(error)) from None
    except (OSError, KeyError, ValueError):
        raise HTTPException(503, "Private evidence could not be saved.") from None

    finally:
        image_slots.release()


@app.post("/api/v1/inspect/video", status_code=202, dependencies=[Depends(authorize)])
async def submit_video(request: Request, filename: str = "inspection.mp4",
                       threshold: float = Query(0.35, ge=0.10, le=0.90),
                       model: str = MODEL_NAME, mode: str = "PPE", project_id: str | None = None,
                       locale: str = Query("en", pattern="^(kk|ru|en)$"),
                       zone: str | None = Query(None, max_length=300)):
    if model != MODEL_NAME or mode not in ("PPE", "PPE + Danger zone"):
        raise HTTPException(422, "Unsupported model or analysis mode.")
    try:
        polygon = parse_polygon(zone or "") if mode == "PPE + Danger zone" else None
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    if project_id:
        await run_in_threadpool(lambda: check_project(project_id, workspace()))
    if not video_upload_slots.acquire(blocking=False):
        raise HTTPException(429, "Video upload is busy.")
    try:
        return await queue_video(request, filename, threshold, project_id, polygon, locale)
    finally:
        video_upload_slots.release()


async def queue_video(request, filename, threshold, project_id, polygon, locale):
    data = await read_upload(request, VIDEO_LIMIT, {"video/mp4"})
    if data[4:8] != b"ftyp":
        raise HTTPException(422, "The upload is not an MP4 container.")
    state = request.app.state
    with state.lock:
        running = sum(job["status"] in ("queued", "running") for job in state.jobs.values())
        if running >= 3:
            raise HTTPException(429, "The video queue is full. Retry after a job completes.")
        while len(state.jobs) >= 12:
            expired = next(key for key, job in state.jobs.items() if job["status"] in ("complete", "failed"))
            shutil.rmtree(state.directory / expired)
            del state.jobs[expired]
        job_id = uuid4().hex
        directory = state.directory / job_id
        directory.mkdir()
        source = directory / "source.mp4"
        source.write_bytes(data)
        state.jobs[job_id] = {"id": job_id, "owner": authorized_scope.get(), "status": "queued", "progress": 0}
    state.pool.submit(run_video, state, job_id, clean_name(filename), threshold, project_id, polygon, locale)
    return {"id": job_id, "status": "queued", "progress": 0}


def run_video(state, job_id, filename, threshold, project_id, polygon, locale):
    def update(**values):
        with state.lock:
            state.jobs[job_id].update(values)
    directory = state.directory / job_id
    source = directory / "source.mp4"
    output = directory / "annotated.mp4"
    update(status="running")
    try:
        report = inspect_video(source, output, filename, threshold, lambda value: update(progress=value), polygon, locale)
        report.update(project_id=project_id, job_id=job_id,
                      original_key=save_evidence(source.read_bytes(), "video/mp4", ".mp4"),
                      annotated_key=save_evidence(output.read_bytes(), "video/mp4", ".mp4"))
        Workspace(state.jobs[job_id]["owner"]).add("video-inspection", report, identifier=job_id)
        update(status="complete", progress=100, report=report)
    except (ValueError, ModelError) as error:
        update(status="failed", error=str(error))
    except Exception:
        update(status="failed", error="Video processing or private storage failed. Check service logs and configuration.")
        import logging
        logging.getLogger(__name__).error("Video job %s failed", job_id)
    finally:
        source.unlink(missing_ok=True)


def job_state(request, identifier):
    with request.app.state.lock:
        job = request.app.state.jobs.get(identifier)
        if job and job["owner"] == authorized_scope.get():
            return dict(job)
    record = workspace().get("video-inspection", identifier)
    if record:
        return {"id": identifier, "status": "complete", "progress": 100, "report": record}
    raise HTTPException(404, "Job not found.")


@app.get("/api/v1/jobs/{job_id}", dependencies=[Depends(authorize)])
def status(job_id: str, request: Request):
    return {key: value for key, value in job_state(request, job_id).items() if key not in ("report", "owner")}


@app.get("/api/v1/jobs/{job_id}/result", dependencies=[Depends(authorize)])
def result(job_id: str, request: Request):
    state = job_state(request, job_id)
    if state["status"] != "complete":
        raise HTTPException(409, "The video result is unavailable.")
    return state["report"]


@app.get("/api/v1/jobs/{job_id}/video", dependencies=[Depends(authorize)])
def video_output(job_id: str, request: Request):
    state = job_state(request, job_id)
    if state["status"] != "complete":
        raise HTTPException(409, "The video result is unavailable.")
    path = request.app.state.directory / job_id / "annotated.mp4"
    if not path.is_file():
        from src.evidence import read_evidence
        key = state["report"].get("annotated_key")
        if not key:
            raise HTTPException(410, "The temporary video is no longer available.")
        return Response(read_evidence(key, VIDEO_LIMIT * 2), media_type="video/mp4",
                        headers={"Cache-Control": "no-store"})
    try:
        output = path.read_bytes()
    except FileNotFoundError:
        raise HTTPException(410, "The temporary video is no longer available.") from None
    return Response(output, media_type="video/mp4", headers={"Cache-Control": "no-store"})
