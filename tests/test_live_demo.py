import shutil

import pytest

from scripts.fetch_model import DEFAULT_PATH, ROOT
from services.video import demo_preview, inspect_video
from src.observations import register_observations, register_photo
from src.platform_store import Workspace
from src.zones import parse_polygon

FULL_FRAME = parse_polygon("0,0\n100,0\n100,100\n0,100")


@pytest.mark.skipif(not DEFAULT_PATH.exists(), reason="Requires the existing approved checkpoint")
def test_real_demo_and_idempotent_risk_registration(monkeypatch, tmp_path):
    import os

    if not (os.getenv("QORGAN_FFMPEG") or shutil.which("ffmpeg")):
        pytest.skip("Live Demo requires FFmpeg")
    monkeypatch.setenv("SITEGUARD_DEVICE", "cpu")
    source = ROOT / "assets/demo.mp4"
    annotated = tmp_path / "annotated.mp4"
    assert demo_preview(source).width > 0
    progress = []
    report = inspect_video(source, annotated, "demo.mp4", .35, progress.append, FULL_FRAME, demo=True)
    assert annotated.read_bytes()[4:8] == b"ftyp"
    assert report["sampled_frames"] == len(report["frame_timeline"]) and report["sampled_frames"] >= 4
    assert any(frame["counts"].get("Person") for frame in report["frame_timeline"])
    assert any(frame["inside"] for frame in report["frame_timeline"])
    zone = [event for event in report["events"] if event["type"] == "Danger zone occupancy"]
    assert len(zone) == 1 and zone[0]["level"] == "High"
    assert progress == sorted(progress)
    store = Workspace("demo", tmp_path / "records.db")
    for _ in range(2):
        register_observations(store, "Live Demo", report, report["events"])
    assert len(store.records("risk")) == len(report["events"])
    assert all(row["demo"] and row["status"] == "Pending Review" and not row["human_verified"]
               for row in store.records("risk"))


def test_uncertain_photo_is_review_and_not_missing_ppe(tmp_path):
    store = Workspace("photo", tmp_path / "records.db")
    register_photo(store, {"inspection_id": "photo", "created_at": "2026-12-05T00:00:00Z",
                           "filename": "example.jpg", "workers": [{"helmet": "Uncertain", "vest": "Detected"}]})
    row, = store.records("risk")
    assert row["hazard"] == "Needs manual review" and row["level"] == "Low"
    assert not row["human_verified"]
