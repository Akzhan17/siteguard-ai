from time import monotonic, sleep

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient

from scripts.fetch_model import DEFAULT_PATH, ROOT
from services.api import app
from services.live import app as live
from src.platform_store import Workspace

HEADERS = {"Authorization": "Bearer test-service-key", "Content-Type": "image/jpeg"}


def test_service_health_authorization_and_upload_checks(monkeypatch):
    monkeypatch.setenv("QORGAN_API_KEY", "test-service-key")
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/api/v1/models").status_code == 401
        assert client.get("/api/v1/models", headers=HEADERS).json()[0]["architecture"] == "YOLOv8s"
        assert client.post("/api/v1/inspect/image", headers=HEADERS, content=b"broken").status_code == 422
        assert client.post("/api/v1/inspect/image", headers={**HEADERS, "Content-Type": "text/plain"},
                           content=b"no").status_code == 415


@pytest.mark.skipif(not DEFAULT_PATH.is_file(), reason="The pinned weights are needed for CPU inference.")
def test_image_api_persists_zone_observation_once(monkeypatch, tmp_path):
    monkeypatch.setenv("QORGAN_API_KEY", "test-service-key")
    monkeypatch.setenv("SITEGUARD_DEVICE", "cpu")
    monkeypatch.setenv("SITEGUARD_DB", str(tmp_path / "incidents.sqlite3"))
    monkeypatch.setenv("QORGAN_LOCAL_EVIDENCE", "1")
    monkeypatch.setenv("QORGAN_EVIDENCE_DIR", str(tmp_path / "evidence"))
    with TestClient(app) as client:
        photo = (ROOT / "assets/sample_images/bridge.jpg").read_bytes()
        params = {"persist": True, "zone": "0,0\n100,0\n100,100\n0,100"}
        for _ in range(2):
            result = client.post("/api/v1/inspect/image", headers=HEADERS, params=params, content=photo)
            assert result.status_code == 200, result.text[:300]
        assert result.json()["report"]["zone_observations"]
        store = Workspace("local")
        assert len(store.incidents()) == 1
        assert store.incidents()[0]["review_status"] == "Pending Review"
        saved = store.get_inspection(result.json()["report"]["inspection_id"])
        assert saved["annotated_key"] == store.incidents()[0]["evidence_key"]
        assert {path.name for path in (tmp_path / "evidence").iterdir()} == {
            saved["original_key"], saved["annotated_key"]
        }


@pytest.mark.skipif(not DEFAULT_PATH.is_file(), reason="The pinned weights are needed for CPU inference.")
def test_real_video_job_and_persistence(monkeypatch, tmp_path):
    monkeypatch.setenv("QORGAN_API_KEY", "test-service-key")
    monkeypatch.setenv("SITEGUARD_DEVICE", "cpu")
    monkeypatch.setenv("SITEGUARD_DB", str(tmp_path / "video.sqlite3"))
    monkeypatch.setenv("QORGAN_LOCAL_EVIDENCE", "1")
    monkeypatch.setenv("QORGAN_EVIDENCE_DIR", str(tmp_path / "evidence"))
    with TestClient(app) as client:
        mp4 = (ROOT / "assets/demo.mp4").read_bytes()
        response = client.post("/api/v1/inspect/video", headers={**HEADERS, "Content-Type": "video/mp4"},
                               params={"mode": "PPE + Danger zone", "zone": "0,0\n100,0\n100,100\n0,100"},
                               content=mp4)
        assert response.status_code == 202, response.text
        identifier = response.json()["id"]
        job = f"/api/v1/jobs/{identifier}"
        end = monotonic() + 25
        while monotonic() < end:
            status = client.get(job, headers=HEADERS).json()
            if status["status"] not in ("queued", "running"):
                break
            sleep(0.1)
        assert status["status"] == "complete", status
        report = client.get(job + "/result", headers=HEADERS).json()
        assert report["sampled_frames"] >= 4 and report["detection_observations"] > 0
        assert report["compliance_rate"] is None
        assert sum(event["type"] == "Danger zone occupancy" for event in report["events"]) == 1
        video = client.get(job + "/video", headers=HEADERS)
        assert video.status_code == 200 and video.content[4:8] == b"ftyp"
    assert Workspace("local").get("video-inspection", identifier)["job_id"] == identifier
    with TestClient(app) as restarted:
        assert restarted.get(job + "/result", headers=HEADERS).json()["job_id"] == identifier
        assert restarted.get(job + "/video", headers=HEADERS).content == video.content


def test_live_demo_is_private_and_rejects_persisting_demo_frames(monkeypatch):
    monkeypatch.setenv("QORGAN_LIVE_KEY", "test-live-key")
    with TestClient(live) as client:
        assert client.get("/").status_code == 401
        auth = ("operator", "test-live-key")
        assert "Qorgan-AI Live" in client.get("/", auth=auth).text
        assert client.get("/locales", auth=auth).json()["ru"]["Demo video"] == "Демонстрационное видео"
        assert client.get("/demo.mp4", auth=auth).status_code == 200
        replay = client.get("/construction-replay.mp4", auth=auth, headers={"Range": "bytes=0-15"})
        assert replay.status_code == 206 and replay.content[4:8] == b"ftyp"
        assert client.post("/frame?persist=true&demo=true", auth=auth,
                           headers={"x-qorgan-action": "frame"}).status_code == 422


def test_project_links_require_a_registered_site_in_the_token_workspace(monkeypatch, tmp_path):
    monkeypatch.setenv("QORGAN_API_KEY", "test-service-key")
    monkeypatch.setenv("QORGAN_WORKSPACE_TOKENS", '{"team-b":"team-b-key"}')
    monkeypatch.setenv("SITEGUARD_DB", str(tmp_path / "project.sqlite3"))
    Workspace("team-b").add("project", {"name": "Private test site"}, identifier="site-b")
    with TestClient(app) as client:
        for project_id in ("public-hospital", "site-b"):
            result = client.post("/api/v1/inspect/image", headers=HEADERS,
                                 params={"project_id": project_id, "persist": True}, content=b"unused")
            assert result.status_code == 404
            result = client.post("/api/v1/inspect/video", headers={**HEADERS, "Content-Type": "video/mp4"},
                                 params={"project_id": project_id}, content=b"unused")
            assert result.status_code == 404
        assert not client.get("/api/v1/operations", headers=HEADERS).json()["projects"]
        other_headers = {"Authorization": "Bearer team-b-key"}
        assert client.get("/api/v1/operations", headers=other_headers).json()["projects"] == [
            {"id": "site-b", "name": "Private test site"}
        ]
