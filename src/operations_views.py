import logging
import sqlite3
from hashlib import sha256

import streamlit as st

from src.equipment import equipment_snapshot
from src.images import ImageError, decode_image
from src.inspection import inspect_image
from src.model_loader import ModelError
from src.reports import local_date, make_safety_report, report_json
from src.risks import ACTIONS, STATUSES, RiskIssue, qyzylorda_today
from src.views import _header, _history, _metrics, _read_workspace, _risk_chart, download_image
from src.zones import draw_zone, parse_polygon, zone_incident, zone_workers

LOG = logging.getLogger(__name__)
DEFAULT_POLYGON = "20,40\n80,40\n85,90\n15,90"


def danger_zone_page(store):
    _header("Site operations", "Danger zone monitoring", "Check whether detected workers overlap a marked area in a photo.")
    st.caption("2D photo demonstration only. It uses the bottom center of each YOLO person box as a foot point. "
               "It cannot predict crane fall zones or measure on-site distance.")
    latest = st.session_state.get("latest_inspection")
    controls, preview = st.columns([1, 1.4], gap="medium")
    with controls:
        choices = ["Upload a photo"]
        if latest and latest.get("original") is not None:
            choices.append("Use latest AI inspection")
        source = st.radio("Image source", choices, key="zone-source")
        image, report, filename, signature = None, None, None, None
        if source == "Use latest AI inspection":
            image, report = latest["original"], latest["report"]
            filename = report["filename"]
        else:
            upload = st.file_uploader("Zone photo", type=["jpg", "jpeg", "png"])
            if upload is not None:
                filename = upload.name.replace("\\", "/").rsplit("/", 1)[-1]
                data = upload.getvalue()
                try:
                    image = decode_image(data)
                except ImageError as error:
                    st.error(str(error))
                signature = (sha256(data).hexdigest(), filename)
                cached = st.session_state.get("zone_analysis")
                if cached and cached["signature"] == signature:
                    report = cached["report"]

        vertex_text = st.text_area(
            "Polygon vertices", DEFAULT_POLYGON, max_chars=300,
            help="Enter one X,Y pair per line in perimeter order. Values are percentages from the top-left.",
        )
        st.caption("Use the grid to locate each corner. Enter X,Y as percentages, one corner per line.")
        try:
            polygon = parse_polygon(vertex_text)
        except ValueError as error:
            polygon = None
            st.error(str(error))
        if st.button("Detect workers", type="primary", disabled=image is None or polygon is None or report is not None):
            try:
                with st.spinner("Running YOLO on the photo…"):
                    report, _ = inspect_image(image, filename, 0.35)
                st.session_state.zone_analysis = {"signature": signature, "report": report}
                st.rerun()
            except ModelError as error:
                st.error(str(error))

    if image is not None:
        workers = zone_workers(report, polygon) if report is not None and polygon else []
        with preview:
            grid = st.checkbox("Show coordinate grid", value=True)
            annotated = draw_zone(image, polygon, workers, grid=grid)
            st.image(annotated, caption=filename, width="stretch")
            if report is not None and polygon:
                download_image(draw_zone(image, polygon, workers) if grid else annotated, f"siteguard-zone-{report['inspection_id']}.png", key="zone")
        if report is not None and polygon:
            _zone_results(store, report, polygon, workers)
    else:
        with preview:
            st.info("Select a photo to preview the polygon.")

    st.divider()
    _incident_register(store)


def _zone_results(store, report, polygon, workers):
    occupied = [worker for worker in workers if worker["inside"]]
    _metrics([
        ("Workers inside zone", len(occupied), "Boundary points count as inside", "red" if occupied else "green"),
        ("Detected workers", len(workers), "YOLO person detections", "navy"),
    ])
    if occupied:
        st.warning(f"{len(occupied)} detected worker(s) inside or on the boundary. Review the marked area on site.")
        st.dataframe([
            {"Worker": worker["worker_id"], "Model confidence": f"{worker['confidence']:.1%}",
             "Foot point (px)": ", ".join(f"{value:.1f}" for value in worker["foot_xy"])}
            for worker in occupied
        ], hide_index=True, width="stretch")
        if st.button("Record incident", icon=":material/save:", disabled=store is None):
            try:
                if store.record_incident(report, zone_incident(report, polygon, occupied)):
                    st.success("Incident recorded.")
                else:
                    st.info("This polygon has already been recorded for this inspection.")
            except (OSError, sqlite3.Error):
                LOG.exception("Could not save danger-zone incident")
                st.error("The incident could not be saved. Please retry.")
    elif workers:
        st.success("No detected worker foot points are inside this polygon.")
    else:
        st.warning("YOLO detected no workers. Verify occupancy directly before relying on this photo.")
    for note in report["quality_notes"]:
        st.caption(note)


def _incident_register(store):
    st.markdown("### Incident register")
    incidents = _read_workspace(store, "incidents")
    if not incidents:
        st.caption("Recorded danger-zone warnings appear here.")
        return
    for incident in incidents:
        with st.expander(f"{incident['status']} · {incident['filename']} · {local_date(incident['created_at'])}"):
            st.write(f"{len(incident['workers_inside'])} detected worker(s) in the polygon.")
            st.caption(f"Inspection {incident['inspection_id']}")
            st.json({"polygon_percent": incident["polygon_percent"], "workers_inside": incident["workers_inside"]},
                    expanded=False)
            if incident["status"] == "Active":
                if st.button("Mark resolved", key=f"resolve-{incident['id']}"):
                    try:
                        store.resolve_incident(incident["id"])
                        st.rerun()
                    except (OSError, sqlite3.Error):
                        LOG.exception("Could not resolve safety incident")
                        st.error("The incident could not be updated. Please retry.")
            else:
                st.caption(f"Resolved {local_date(incident['resolved_at'])}")


def risk_page(store):
    _header("Site operations", "Daily risk assessment", "Record hazards, prioritize corrective actions and track inspection deadlines.")
    today = qyzylorda_today()
    with st.expander("Add a risk issue", expanded=True):
        with st.form("risk-form", clear_on_submit=True):
            description = st.text_area("Description", max_chars=500)
            category = st.selectbox("Hazard category", tuple(ACTIONS))
            st.caption("Score each factor from 1 (lowest) to 5 (highest).")
            severity_col, likelihood_col, exposure_col = st.columns(3)
            severity = severity_col.number_input("Severity", 1, 5, 3)
            likelihood = likelihood_col.number_input("Likelihood", 1, 5, 3)
            exposure = exposure_col.number_input("Exposure", 1, 5, 3)
            status_col, due_col = st.columns(2)
            status = status_col.selectbox("Inspection status", STATUSES)
            due = due_col.date_input("Due date", today)
            if st.form_submit_button("Save issue", type="primary", disabled=store is None):
                try:
                    store.add_risk(RiskIssue.create(description, category, severity, likelihood, exposure, status, due))
                    st.success("Risk issue saved.")
                except ValueError as error:
                    st.error(str(error))
                except (OSError, sqlite3.Error):
                    LOG.exception("Could not add risk issue")
                    st.error("The issue could not be saved. Please retry.")

    issues = _read_workspace(store, "risks")
    open_issues = [issue for issue in issues if issue.status != "Closed"]
    _metrics([
        ("Critical issues", sum(issue.priority == "Critical" for issue in open_issues), "Score 75–125", "red"),
        ("High-risk issues", sum(issue.priority == "High" for issue in open_issues), "Score 40–74", "orange"),
        ("Overdue inspections", sum(issue.overdue(today) for issue in open_issues), "Pending or in progress", "orange"),
    ])
    st.caption("Risk score = severity × likelihood × exposure. Low 1–14 · Moderate 15–39 · High 40–74 · Critical 75–125.")
    st.markdown("### Open risk distribution")
    _risk_chart(open_issues)
    if not issues:
        return
    st.markdown("### Risk register")
    st.dataframe([
        {"Issue": issue.description, "Hazard": issue.category, "Score": issue.score, "Priority": issue.priority,
         "Status": issue.status, "Due": issue.due_date.isoformat(), "Overdue": issue.overdue(today),
         "Corrective action": ACTIONS[issue.category]}
        for issue in issues
    ], hide_index=True, width="stretch")
    by_id = {issue.id: issue for issue in issues}
    with st.expander("Update inspection status"):
        chosen = st.selectbox("Risk issue", tuple(by_id), format_func=lambda key: f"{by_id[key].description} · {key[:8]}")
        updated = st.selectbox("New status", STATUSES, index=STATUSES.index(by_id[chosen].status), key=f"status-{chosen}")
        if st.button("Update status", disabled=updated == by_id[chosen].status):
            try:
                store.set_risk_status(chosen, updated)
                st.rerun()
            except (OSError, sqlite3.Error):
                LOG.exception("Could not update risk issue")
                st.error("The risk status could not be updated. Please retry.")


def equipment_page():
    _header("Site operations", "Equipment health", "Compare sample sensor readings with demonstration thresholds.")
    st.info("Simulated data. Readings and thresholds are illustrative. There is no Caterpillar sensor integration "
            "or validated predictive maintenance.")
    st.caption("Normal = zero flags · Watch = one flag · Service review = two or more flags. "
               "Engine hours are shown for context. Values at a limit are within range.")
    fleet = equipment_snapshot()
    for tab, item in zip(st.tabs([item["equipment"] for item in fleet]), fleet):
        with tab:
            tone = {"Normal": "green", "Watch": "orange", "Service review": "red"}[item["status"]]
            _metrics([("Simulated equipment status", item["status"], f"{item['anomalies']} flagged readings", tone)])
            st.dataframe([
                {"Sensor": reading["sensor"], "Sample reading": f"{reading['value']:g} {reading['unit']}",
                 "Min": "—" if reading["minimum"] is None else str(reading["minimum"]),
                 "Max": "—" if reading["maximum"] is None else str(reading["maximum"]),
                 "Result": reading["flag"] or ("Context only" if reading["sensor"] == "Engine hours" else "Within range")}
                for reading in item["readings"]
            ], hide_index=True, width="stretch")


def safety_reports_page(store):
    _header("Site operations", "Safety reports", "Export inspection evidence and a snapshot of the workspace.")
    reports = _history(store)
    latest = st.session_state.get("latest_inspection")
    if latest and all(row["inspection_id"] != latest["report"]["inspection_id"] for row in reports):
        reports.insert(0, latest["report"])
    by_id = {report["inspection_id"]: report for report in reports}
    if by_id:
        selection = st.selectbox(
            "Include AI inspection", (*by_id, None),
            format_func=lambda key: f"{by_id[key]['filename']} · {key[:8]}" if key else "Workspace summary only",
        )
    else:
        selection = None
        st.caption("Run an AI inspection to include detection evidence. A workspace-only report is available now.")
    issues = _read_workspace(store, "risks")
    incidents = _read_workspace(store, "incidents")
    report = make_safety_report(by_id.get(selection), incidents, issues, equipment_snapshot(), qyzylorda_today())
    _metrics([
        ("Detection results", "Included" if selection else "No photo", "Selected inspection", "navy"),
        ("Safety incidents", len(incidents), "Saved in this workspace", "orange"),
        ("Risk issues", len(issues), "Saved in this workspace", "navy"),
        ("Equipment", len(report["equipment"]), "Simulated equipment units", "navy"),
    ])
    st.markdown("### Summary recommendations")
    for recommendation in report["recommendations"]:
        st.write(f"• {recommendation}")
    st.download_button(
        "Download safety report", report_json(report), file_name="siteguard-safety-report.json",
        mime="application/json", icon=":material/download:", on_click="ignore",
    )
