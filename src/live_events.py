"""Timestamp and debounce observed monitoring transitions in the authorized workspace."""
from hashlib import sha256
from time import time


def record_observations(store, feed, report, zone, cooldown, now=None, *, project_id=None):
    instant = time() if now is None else now
    observations = {"Potential PPE violations": report["summary"]["violations"],
                    "Workers inside zone": len(report.get("zone_observations", []))}
    for category, count in observations.items():
        identifier = sha256(f"{feed}:{category}:{zone if category == 'Workers inside zone' else ''}".encode()).hexdigest()
        if project_id:
            identifier = sha256(f"{project_id}:{identifier}".encode()).hexdigest()
        state = store.get("monitor-state", identifier)
        if not count and not state:
            continue
        if state and (bool(count) == state["active"] or count and instant - state["last_event"] < cooldown):
            continue
        changes = {"active": bool(count), "last_event": instant if count else state["last_event"]}
        if state:
            try:
                store.revise("monitor-state", state, changes)
            except ValueError:
                continue
        elif not store.add("monitor-state", changes, identifier=identifier):
            continue
        if count:
            store.add("live-event", {"category": category, "count": count, "observed_at": report["created_at"],
                                     "review_status": "Pending Review", "source": "Camera",
                                     "project_id": project_id,
                                     "zone": zone if category == "Workers inside zone" else None})
