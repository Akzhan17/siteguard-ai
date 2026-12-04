import json
from dataclasses import asdict
from datetime import datetime, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from src.safety import summarize

LOCAL_ZONE = ZoneInfo("Asia/Qyzylorda")


def make_report(filename, image_size, threshold, model, detections, workers, notes, duration):
    return {
        "schema_version": 1,
        "inspection_id": str(uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "filename": filename,
        "model": model.name,
        "device": model.device,
        "confidence_threshold": threshold,
        "analysis_seconds": round(duration, 2),
        "image_size": {"width": image_size[0], "height": image_size[1]},
        "box_format": "xyxy pixels in the orientation-corrected analysis image",
        "quality_notes": notes,
        "summary": summarize(detections, workers),
        "detections": [asdict(item) for item in detections],
        "workers": [asdict(worker) for worker in workers],
    }


def report_json(report) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2)


def local_date(value: str) -> str:
    return datetime.fromisoformat(value).astimezone(LOCAL_ZONE).strftime("%d %b %Y · %H:%M")


def make_safety_report(inspection, incidents, issues, equipment, today) -> dict:
    recommendations = []
    if inspection and inspection["summary"]["violations"]:
        recommendations.append("Verify the potential PPE violations against the photo and on site.")
    if inspection and (inspection["quality_notes"] or inspection["summary"]["unresolved"]
                       or not inspection["summary"]["people"]):
        recommendations.append("Review uncertain detections and obtain a clearer photo if needed.")
    if any(incident["status"] == "Active" for incident in incidents):
        recommendations.append("Review active danger-zone incidents and confirm occupancy on site.")
    if any(issue.status != "Closed" and issue.priority in ("High", "Critical") for issue in issues):
        recommendations.append("Assign corrective actions for outstanding high and critical risks.")
    if any(issue.overdue(today) for issue in issues):
        recommendations.append("Schedule the overdue inspections and track them to completion.")
    recommendations.append("Confirm equipment condition through actual site inspections and manufacturer guidance.")
    return {
        "schema_version": 1,
        "report_type": "workspace_safety_report",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "detection_results": inspection,
        "safety_incidents": incidents,
        "risk_assessment": [issue.as_report(today) for issue in issues],
        "equipment_source": "simulated",
        "equipment": equipment,
        "recommendations": recommendations,
    }
