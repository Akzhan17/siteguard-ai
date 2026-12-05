"""Validation and review rules for Qorgan-AI workspace records."""
from datetime import date
from math import isfinite
from urllib.parse import urlsplit

from src.platform_store import timestamp

CATEGORIES = ("Residential", "Healthcare", "Roads", "Bridges", "Public buildings", "Commercial", "Other infrastructure")
PROJECT_STATUSES = ("Unknown", "Planned", "Under construction", "Completed")
RISK_STATES = ("Pending Review", "Open", "In Progress", "Resolved", "Rejected")
RISK_SOURCES = ("Manual", "AI Inspection", "Danger Zones", "Equipment Health", "Qorgan-AI Live", "Live Demo")
DEFAULT_MATRIX = (5, 10, 17)
DEFECTS = ("Hydraulic leakage", "Oil leakage", "Cracks", "Corrosion", "Damaged tires or tracks",
           "Damaged safety guards", "Visible smoke", "Other visible defects")
READINGS = ("Engine temperature", "Oil pressure", "Hydraulic pressure", "Battery voltage",
            "Operating hours", "Fuel consumption", "Vibration")


def validate_equipment_thresholds(thresholds):
    if not isinstance(thresholds, dict):
        raise ValueError("Enter valid equipment details and ranges.")
    for sensor, values in thresholds.items():
        if (sensor not in READINGS or not isinstance(values, list) or len(values) != 2
                or not all(type(value) in (int, float) and isfinite(value) for value in values)
                or values[0] < 0 or values[0] > values[1]):
            raise ValueError("Enter valid equipment details and ranges.")
    return thresholds


def https_url(value):
    url = urlsplit(value or "")
    return bool(url.scheme == "https" and url.hostname and not url.username and not url.password)


def project_data(name, category, status, *, description="", address="", contractor="", source_url="",
                 coordinate_source="", coordinates=None, verified=False):
    if not name.strip() or category not in CATEGORIES or status not in PROJECT_STATUSES:
        raise ValueError("Enter the project name, category and status.")
    if source_url and not https_url(source_url):
        raise ValueError("Enter a valid HTTPS source URL.")
    if verified and not source_url:
        raise ValueError("Verified projects require an HTTPS source.")
    if coordinates is not None:
        latitude, longitude = coordinates
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError("Coordinates are outside the valid range.")
        if not https_url(coordinate_source):
            raise ValueError("Coordinates require an HTTPS evidence source.")
    return dict(name=name.strip(), category=category, status=status, description=description.strip(),
                address=address.strip(), contractor=contractor.strip(), source_url=source_url,
                coordinate_source=coordinate_source, coordinates=coordinates,
                verification_status="Verified" if verified else "Unverified",
                last_verified_at=timestamp() if verified else None)


def priority(probability, severity, matrix=DEFAULT_MATRIX):
    if (type(probability) is not int or type(severity) is not int
            or not 1 <= probability <= 5 or not 1 <= severity <= 5):
        raise ValueError("Probability and severity must be integers from 1 to 5.")
    low, high, critical = matrix
    if not 2 <= low < high < critical <= 25:
        raise ValueError("Risk thresholds must be increasing and within 2–25.")
    score = probability * severity
    return score, "Critical" if score >= critical else "High" if score >= high else "Medium" if score >= low else "Low"


def propose_risk(source, hazard, description, probability, severity, *, project_id=None, evidence=None,
                 matrix=DEFAULT_MATRIX, location=""):
    if source not in RISK_SOURCES or not hazard.strip() or not description.strip():
        raise ValueError("Enter a valid risk source, hazard and description.")
    if source != "Manual" and not evidence:
        raise ValueError("Source evidence is required.")
    score, level = priority(probability, severity, matrix)
    return dict(source=source, hazard=hazard.strip(), description=description.strip(), probability=probability,
                severity=severity, score=score, level=level, matrix=list(matrix), location=location.strip(),
                project_id=project_id, evidence=evidence, status="Pending Review", human_verified=False,
                history=[], responsible_person="", corrective_action="", deadline=None, resolved_at=None)


def review_risk(record, status, reviewer, *, responsible="", action="", deadline=None):
    allowed = {
        "Pending Review": ("Open", "Rejected"), "Open": ("In Progress", "Resolved"),
        "In Progress": ("Resolved",), "Resolved": (), "Rejected": (),
    }
    if status not in allowed[record["status"]] or not reviewer.strip():
        raise ValueError("Choose a valid transition and enter the reviewer name.")
    if status in ("Open", "In Progress") and (not responsible.strip() or not action.strip() or not deadline):
        raise ValueError("Assign a responsible person, corrective action and deadline.")
    now = timestamp()
    return dict(status=status, human_verified=status != "Rejected",
                responsible_person=responsible.strip(), corrective_action=action.strip(),
                deadline=deadline.isoformat() if deadline else None, resolved_at=now if status == "Resolved" else None,
                history=[*record["history"], {"status": status, "reviewer": reviewer.strip(), "at": now}])


def equipment_assessment(asset, defects, readings, histories, maintenance, comments, approved):
    if set(defects) - set(DEFECTS) or set(readings) - set(READINGS):
        raise ValueError("Choose supported defects and operational readings.")
    outliers = []
    for name, reading in readings.items():
        if not isfinite(reading) or reading < 0:
            raise ValueError("Enter nonnegative, finite operational readings.")
        bounds = asset["thresholds"].get(name)
        if bounds and not bounds[0] <= reading <= bounds[1]:
            outliers.append(name)
    repeated = sorted(set(defects) & {item for entry in histories for item in entry["defects"]})
    prior_outliers = {name for assessment in histories[:4] for name in assessment["outliers"]}
    recurring_parameters = sorted(prior_outliers.intersection(outliers))
    service = max(maintenance, key=lambda entry: entry["service_date"], default=None)
    interval = asset.get("service_interval_hours")
    elapsed_hours = readings.get("Operating hours", 0) - (service.get("hours", 0) if service else 0)
    due = bool(interval and service and "Operating hours" in readings and elapsed_hours >= interval)
    max_days = asset.get("service_interval_days")
    overdue_date = bool(service and max_days and
                       (date.today() - date.fromisoformat(service["service_date"])).days >= max_days)
    priority_label = "High" if repeated or recurring_parameters or due or overdue_date else (
        "Medium" if defects or outliers else "Low")
    measured = bool(readings or defects or approved)
    recommendations = []
    if defects:
        recommendations.append("Have a qualified mechanic verify the recorded visual defects.")
    if outliers:
        recommendations.append("Verify abnormal readings against the machine procedure and repeat measurements.")
    if due or overdue_date:
        recommendations.append("Review the maintenance schedule and arrange the due service.")
    if not recommendations:
        recommendations.append("Continue the documented equipment inspection schedule.")
    return dict(equipment_id=asset["id"], project_id=asset.get("project_id"), defects=list(defects), readings=readings,
                thresholds=asset["thresholds"], outliers=outliers, repeated_defects=repeated,
                recurring_parameters=recurring_parameters, service_due=due, service_overdue=overdue_date,
                maintenance_priority=priority_label, health_score=max(
                    0, 100 - 12 * len(defects) - 10 * len(outliers) - 15 * int(due or overdue_date)
                ) if measured else None, comments=comments.strip(), human_reviewed=approved,
                source="Manual", recommendations=recommendations, assessment_date=date.today().isoformat())
