import io
import json
from types import SimpleNamespace

import pytest
from PIL import Image

from src.database import InspectionStore
from src.detection import NO_HELMET, PERSON, Detection
from src.images import ImageError, annotate, decode_image, quality_notes
from src.reports import make_report
from src.safety import MISSING_HELMET, REVIEW, assess_workers, summarize


def test_no_people_has_no_compliance_ratio():
    summary = summarize([], [])
    assert summary["overall_status"] == REVIEW
    assert summary["compliance_ratio"] is None
    assert not summary["violations"]


def test_violation_count_is_worker_level_and_preserves_uncertain_item():
    detections = [
        Detection(PERSON, .9, (30, 35, 130, 220)),
        Detection(NO_HELMET, .85, (65, 39, 92, 60)),
        Detection(PERSON, .9, (150, 35, 250, 220)),
    ]
    workers = assess_workers(detections, (330, 250))
    assert workers[0].status == MISSING_HELMET
    assert workers[0].vest == "Uncertain"
    summary = summarize(detections, workers)
    assert summary["people"] == summary["unresolved"] == 2
    assert summary["violations"] == summary["review"] == 1
    assert summary["compliance_ratio"] == 0


def pixels(format, width=300, height=200):
    output = io.BytesIO()
    Image.new("RGB", (width, height)).save(output, format)
    return output.getvalue()


def test_image_format_size_resize_and_quality():
    assert decode_image(pixels("PNG", 2000, 1000)).size == (1600, 800)
    assert quality_notes(decode_image(pixels("JPEG")))
    for bad in (b"invalid JPG", pixels("GIF"), pixels("PNG", 120, 180), b"0" * (12 * 1024 * 1024 + 1)):
        with pytest.raises(ImageError):
            decode_image(bad)


def test_annotation_keeps_size_and_renders_boxes():
    image = decode_image(pixels("PNG"))
    detection = Detection(PERSON, .9, (30, 40, 140, 188))
    result = annotate(image, [detection], assess_workers([detection], image.size))
    assert result.size == image.size
    assert result.getpixel((30, 100)) != image.getpixel((30, 100))


def test_sqlite_persistence_isolation_idempotence_and_delete(tmp_path):
    path = tmp_path / "reports.sqlite3"
    store = InspectionStore("session-a", path)
    report = make_report("sample.png", (300, 200), .35,
                         SimpleNamespace(name="test", device="cpu"), [], [], [], 0.12)
    store.save(report)
    store.save(report)
    assert InspectionStore("session-a", path).list() == [json.loads(json.dumps(report))]
    another = InspectionStore("session-b", path)
    assert another.list() == []
    another.delete(report["inspection_id"])
    assert len(store.list()) == 1
    store.delete(report["inspection_id"])
    assert store.list() == []
