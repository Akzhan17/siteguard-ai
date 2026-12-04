from datetime import date
from io import BytesIO

import pytest
from PIL import Image

from scripts.fetch_model import DEFAULT_PATH, ROOT
from src.database import InspectionStore
from src.equipment import equipment_snapshot
from src.images import decode_image
from src.inspection import inspect_image
from src.reports import make_safety_report, report_json
from src.risks import RiskIssue, risk_priority
from src.zones import draw_zone, parse_polygon, zone_incident, zone_workers

TODAY = date(2026, 12, 5)
AREA = parse_polygon("10,10\n90,10\n90,90\n10,90")


def _worker(identifier, box):
    return {"worker_id": identifier, "person": {"box": box, "confidence": 0.85}}


def _report(*workers):
    return {
        "inspection_id": "first",
        "created_at": "2026-12-05T12:00:00+00:00",
        "filename": "site.jpg",
        "workers": workers,
        "image_size": {"width": 200, "height": 100},
        "summary": {"people": len(workers), "violations": 1, "unresolved": 0},
        "quality_notes": [],
    }


@pytest.mark.parametrize(("score", "priority"), [
    (1, "Low"), (14, "Low"), (15, "Moderate"), (39, "Moderate"),
    (40, "High"), (74, "High"), (75, "Critical"), (125, "Critical"),
])
def test_risk_priority_cutoffs(score, priority):
    assert risk_priority(score) == priority


def test_risk_score_validation_and_due_date():
    issue = RiskIssue.create("Crane access", "Lifting operations", 5, 5, 4, "Pending", date(2026, 12, 4))
    assert issue.score == 100
    assert issue.priority == "Critical"
    assert issue.overdue(TODAY)
    assert not issue.overdue(date(2026, 12, 4))
    assert "lift plan" in issue.as_report(TODAY)["corrective_action"]
    with pytest.raises(ValueError):
        RiskIssue.create("Invalid rating", "PPE", 6, 1, 1, "Pending", TODAY)


@pytest.mark.parametrize("text", [
    "1,1\n2,2", "0,0\n100,100\n0,100\n100,0", "1,2\n1,2\n3,4",
    "0,0\n101,0\n0,100", "5,5,5\n10,10\n20,20", "0,0\n50,50\n100,100",
])
def test_polygon_rejects_invalid_vertices(text):
    with pytest.raises(ValueError):
        parse_polygon(text)


def test_zone_uses_bottom_center_and_counts_boundary_with_concave_polygon():
    report = _report(_worker(1, (60, 1, 100, 40)), _worker(2, (160, 4, 200, 70)),
                     _worker(3, (110, 25, 130, 70)), _worker(4, (0, 0, 20, 85)))
    polygon = parse_polygon("10,10\n90,10\n90,90\n70,90\n70,50\n50,50\n50,90\n10,90")
    workers = zone_workers(report, polygon)
    assert [worker["inside"] for worker in workers] == [True, True, False, False]
    assert workers[0]["foot_xy"] == (80, 40)
    assert zone_workers(_report(), polygon) == []


def test_scope_status_incident_dedup_and_combined_export(tmp_path):
    path = tmp_path / "existing.sqlite3"
    site = InspectionStore("site", path)
    other = InspectionStore("other", path)
    issue = RiskIssue.create("Overdue inspection", "PPE", 5, 5, 4, "Pending", date(2026, 12, 4))
    site.add_risk(issue)
    assert InspectionStore("site", path).risks() == [issue]
    assert other.risks() == []
    other.set_risk_status(issue.id, "Closed")
    assert site.risks()[0].overdue(TODAY)

    report = _report(_worker(1, (90, 10, 110, 50)))
    site.save(report)
    occupied = zone_workers(report, AREA)
    incident = zone_incident(report, AREA, occupied)
    reordered = tuple(reversed(AREA[1:] + AREA[:1]))
    assert incident["id"] == zone_incident(report, reordered, occupied)["id"]
    assert site.record_incident(report, incident)
    assert not site.record_incident(report, incident)
    assert len(site.list()) == 1
    assert other.incidents() == []
    other.resolve_incident(incident["id"])
    fleet = equipment_snapshot()
    assert [unit["status"] for unit in fleet] == ["Normal", "Watch", "Service review"]
    assert all(len(unit["readings"]) == 5 for unit in fleet)
    bundle = make_safety_report(report, site.incidents(), site.risks(), fleet, TODAY)
    assert bundle["safety_incidents"][0]["status"] == "Active"
    assert bundle["detection_results"] == report
    assert bundle["risk_assessment"][0]["overdue"]
    assert bundle["equipment_source"] == "simulated"
    assert "overdue inspections" in report_json(bundle)
    assert not other.confirm_incident(incident["id"], "Review test")
    with pytest.raises(ValueError, match="reviewer"):
        site.confirm_incident(incident["id"], " ")
    assert site.confirm_incident(incident["id"], "Review test")
    assert not site.confirm_incident(incident["id"], "Second reviewer")
    assert InspectionStore("site", path).incidents()[0]["review_status"] == "Confirmed"
    site.resolve_incident(incident["id"])
    assert site.incidents()[0]["status"] == "Resolved"
    assert not site.record_incident(report, incident)
    assert site.incidents()[0]["status"] == "Resolved"
    site.set_risk_status(issue.id, "Inspected")
    assert not site.risks()[0].overdue(TODAY)


@pytest.mark.skipif(not DEFAULT_PATH.exists(), reason="Run python -m scripts.fetch_model for real CPU inference.")
def test_real_yolo_zone_check_and_png_output(monkeypatch):
    monkeypatch.setenv("SITEGUARD_DEVICE", "cpu")
    monkeypatch.delenv("SITEGUARD_MODEL", raising=False)
    image = decode_image((ROOT / "assets/sample_images/bridge.jpg").read_bytes())
    report, ppe_image = inspect_image(image, "bridge.jpg", 0.35)
    workers = zone_workers(report, parse_polygon("0,0\n100,0\n100,100\n0,100"))
    assert len(workers) == report["summary"]["people"] > 0
    assert all(worker["inside"] for worker in workers)

    for output in (ppe_image, draw_zone(image, AREA, workers)):
        data = BytesIO()
        output.save(data, format="PNG")
        data.seek(0)
        with Image.open(data) as downloaded:
            assert downloaded.size == image.size
            assert downloaded.tobytes() != image.tobytes()
