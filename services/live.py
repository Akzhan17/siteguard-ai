"""Separate authenticated operator interface; inference stays in the processing service."""
from hmac import compare_digest
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.security.utils import get_authorization_scheme_param
from starlette.concurrency import run_in_threadpool
from base64 import b64decode
from binascii import Error as DecodeError

from scripts.fetch_model import ROOT
from services.uploads import read_upload
from src.i18n import LANGUAGES, phrases
from src.service_client import ServiceError, service_call

app = FastAPI(title="Qorgan-AI Live", docs_url=None, redoc_url=None, openapi_url=None)
ASSETS = Path(__file__).with_name("live_assets")


@app.middleware("http")
async def protect(request, call_next):
    if request.url.path == "/health":
        return await call_next(request)
    key = os.getenv("QORGAN_LIVE_KEY", "")
    scheme, encoded = get_authorization_scheme_param(request.headers.get("Authorization"))
    try:
        provided = b64decode(encoded, validate=True).partition(b":")[2] if scheme.lower() == "basic" else b""
    except DecodeError:
        provided = b""
    if not key or not compare_digest(provided, key.encode()):
        return JSONResponse({"detail": "Private operator access required."}, status_code=401 if key else 503,
                            headers={"WWW-Authenticate": 'Basic realm="Qorgan-AI Live"', "Cache-Control": "no-store"})
    response = await call_next(request)
    response.headers.update({
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; media-src 'self' blob:; frame-ancestors 'none'",
        "Permissions-Policy": "camera=(self), microphone=()", "Referrer-Policy": "no-referrer",
    })
    return response


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/")
def main():
    return HTMLResponse((ASSETS / "index.html").read_text(encoding="utf-8"))


@app.get("/style.css")
def stylesheet():
    return FileResponse(ASSETS / "style.css", media_type="text/css")


@app.get("/main.js")
def javascript():
    return FileResponse(ASSETS / "main.js", media_type="text/javascript")


@app.get("/locales")
def locales():
    return {key: phrases(key) for key in LANGUAGES}


@app.get("/demo.mp4")
def demo_video():
    return FileResponse(ROOT / "assets" / "demo.mp4", media_type="video/mp4")


@app.get("/construction-replay.mp4")
def construction_replay():
    return FileResponse(ROOT / "assets" / "construction-replay.mp4", media_type="video/mp4")


@app.get("/operations")
def summary():
    try:
        return service_call("/api/v1/operations")
    except ServiceError:
        raise HTTPException(503, "The inference service is unavailable.") from None


@app.post("/frame")
async def frame(request: Request, persist: bool = False, demo: bool = False, zone: str | None = Query(None, max_length=300),
                feed: str | None = Query(None, pattern=r"^[a-f0-9-]{36}$"), cooldown: int = Query(30, ge=2, le=3600),
                locale: str = Query("kk", pattern="^(kk|ru|en)$"), project_id: str | None = Query(None, max_length=64)):
    if request.headers.get("x-qorgan-action") != "frame":
        raise HTTPException(403, "Unsupported request.")
    if demo and (persist or feed or project_id):
        raise HTTPException(422, "Demo frames cannot be saved as operational observations.")
    data = await read_upload(request, 12 * 1024 * 1024, {"image/jpeg"})
    query = {"locale": locale, "filename": "demo-frame.jpg" if demo else "camera-frame.jpg", "persist": str(persist).lower()}
    if feed:
        query.update(feed=feed, cooldown=cooldown)
    if project_id and (feed or persist):
        query["project_id"] = project_id
    if zone:
        query["zone"] = zone
    try:
        return await run_in_threadpool(service_call, "/api/v1/inspect/image",
                                       query=query, data=data, media="image/jpeg")
    except ServiceError:
        raise HTTPException(503, "The inference service is unavailable.") from None
