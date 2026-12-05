"""Translate supported detection evidence into reviewable workspace risks."""
from collections import Counter
from hashlib import sha256
import logging

from src.workflows import propose_risk

RISK_LEVELS = ("High", "Medium", "Low")
RISK_COLORS = {"High": "#ff615f", "Medium": "#ffac58", "Low": "#52d6a7"}
DEFAULT_RULES = {"Danger zone occupancy": "High", "Missing helmet": "High",
                 "Missing safety vest": "Medium", "Needs manual review": "Low"}


def display_level(level):
    return {"Critical": "High", "Moderate": "Medium"}.get(level, level)


def observation_counts(workers):
    counts = Counter()
    for worker in workers:
        if worker["helmet"] == "Potentially missing":
            counts["Missing helmet"] += 1
        if worker["vest"] == "Potentially missing":
            counts["Missing safety vest"] += 1
        if "Uncertain" in (worker["helmet"], worker["vest"]):
            counts["Needs manual review"] += 1
    return counts


def risk_rules(store):
    config = store.get("settings", "observation-rules") if hasattr(store, "get") else None
    return {**DEFAULT_RULES, **(config or {}).get("rules", {})}


def register_observations(store, source, report, events, *, evidence_id=None, notify=False):
    if not hasattr(store, "add"):
        return
    evidence = evidence_id or report["inspection_id"]
    rules = risk_rules(store)
    for event in events:
        hazard = event["type"]
        if hazard not in rules:
            continue
        seconds = event.get("timestamp_seconds")
        risk = propose_risk(source, hazard, hazard, 1, 1, project_id=report.get("project_id"), evidence=evidence)
        observation_id = sha256(repr((source, evidence, hazard, seconds)).encode()).hexdigest()
        risk.update(level=rules[hazard], score=None, count=event["count"], timestamp_seconds=seconds,
                    observed_at=report["created_at"], filename=report["filename"],
                    evidence_key=report.get("annotated_key"), demo=source == "Live Demo")
        saved = store.add("risk", risk, identifier=observation_id)
        if saved and notify and saved["level"] == "High":
            from src.notifications import notify_high_risk

            try:
                notify_high_risk(store, saved)
            except Exception:
                logging.getLogger(__name__).warning("Could not record automatic Telegram delivery.")


def register_photo(store, report, *, notify=False):
    events = [{"type": kind, "count": count} for kind, count in observation_counts(report["workers"]).items()]
    register_observations(store, "AI Inspection", report, events, notify=notify)
