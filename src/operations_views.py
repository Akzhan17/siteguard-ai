import logging
import sqlite3
from hashlib import sha256

import streamlit as st

from src.equipment import equipment_snapshot
from src.images import ImageError, decode_image
from src.i18n import t
from src.inspection import inspect_image
from src.model_loader import ModelError
from src.reports import local_date, make_safety_report, report_json
from src.risks import ACTIONS, STATUSES, RiskIssue, qyzylorda_today
from src.views import _header, _history, _metrics, _read_workspace, _risk_chart, download_image
from src.zones import draw_zone, parse_polygon, zone_incident, zone_workers

LOG = logging.getLogger(__name__)
DEFAULT_POLYGON = "20,40\n80,40\n85,90\n15,90"


def danger_zone_page(store, *, admin=False):
    _header(t("Site operations"), t("Danger zone monitoring"), t("Check whether detected workers overlap a marked area in a photo."))
    st.caption(t('2D photo demonstration only. It uses the bottom center of each YOLO person box as a foot point. It cannot predict crane fall zones or measure on-site distance.'))
    locale = st.session_state.get("locale", "en")
    project = None
    if hasattr(store, "records"):
        from src.platform_views import choose_project
        project = choose_project(store, "danger-project")
    latest = st.session_state.get("latest_inspection")
    controls, preview = st.columns([1, 1.4], gap="medium")
    with controls:
        choices = ["Upload a photo"]
        if latest and latest.get("original") is not None:
            choices.append("Use latest AI inspection")
        source = st.radio(t("Image source"), choices, key="zone-source", format_func=t)
        image, report, filename, signature = None, None, None, None
        if source == "Use latest AI inspection":
            image, report = latest["original"], latest["report"]
            filename = report["filename"]
            if project and project != report.get("project_id"):
                st.warning(t("The selected project differs from the saved inspection project."))
        else:
            upload = st.file_uploader(t("Zone photo"), type=["jpg", "jpeg", "png"])
            if upload is not None:
                filename = upload.name.replace("\\", "/").rsplit("/", 1)[-1]
                data = upload.getvalue()
                try:
                    image = decode_image(data)
                except ImageError as error:
                    st.error(t(str(error)))
                signature = (sha256(data).hexdigest(), filename, project)
                cached = st.session_state.get("zone_analysis")
                if cached and cached["signature"] == signature:
                    report = cached["report"]

        vertex_text = st.text_area(
            t("Polygon vertices"), DEFAULT_POLYGON, max_chars=300,
            help=t("Enter one X,Y pair per line in perimeter order. Values are percentages from the top-left."),
        )
        st.caption(t('Use the grid to locate each corner. Enter X,Y as percentages, one corner per line.'))
        try:
            polygon = parse_polygon(vertex_text)
        except ValueError as error:
            polygon = None
            st.error(t(str(error)))
        if st.button(t("Detect workers"), type="primary", disabled=image is None or polygon is None or report is not None):
            try:
                with st.spinner(t('Running YOLO on the photo…')):
                    report, _ = inspect_image(image, filename, 0.35)
                    report.update(project_id=project, source_type="Uploaded photograph")
                st.session_state.zone_analysis = {"signature": signature, "report": report}
                st.rerun()
            except ModelError as error:
                st.error(t(str(error)))

    if image is not None:
        workers = zone_workers(report, polygon) if report is not None and polygon else []
        with preview:
            grid = st.checkbox(t("Show coordinate grid"), value=True)
            annotated = draw_zone(image, polygon, workers, grid=grid, locale=locale)
            st.image(annotated, caption=filename, width="stretch")
            if report is not None and polygon:
                download_image(draw_zone(image, polygon, workers, locale=locale) if grid else annotated, f"qorgan-zone-{report['inspection_id']}.png", key="zone")
        if report is not None and polygon:
            _zone_results(store, report, polygon, workers, annotated=annotated if admin else None, admin=admin)
    else:
        with preview:
            st.info(t('Select a photo to preview the polygon.'))

    st.divider()
    _incident_register(store, admin=admin)


def _zone_results(store, report, polygon, workers, *, annotated=None, admin=False):
    occupied = [worker for worker in workers if worker["inside"]]
    _metrics([
        (t("Workers inside zone"), len(occupied), "Boundary points count as inside", "red" if occupied else "green"),
        (t("Detected workers"), len(workers), "YOLO person detections", "navy"),
    ])
    if occupied:
        st.warning(t("{count} detected worker(s) inside or on the boundary. Review the marked area on site.", count=len(occupied)))
        st.dataframe([
            {t("Worker"): worker["worker_id"], t("Model confidence"): f"{worker['confidence']:.1%}",
             t("Foot point (px)"): ", ".join(f"{value:.1f}" for value in worker["foot_xy"])}
            for worker in occupied
        ], hide_index=True, width="stretch")
        if store:
            try:
                from src.observations import register_observations
                incident = zone_incident(report, polygon, occupied)
                saved = next((row for row in store.incidents() if row["id"] == incident["id"]), None)
                if not saved:
                    incident.update(review_status="Pending Review", project_id=report.get("project_id"))
                    if annotated is not None:
                        import io
                        from src.evidence import save_evidence
                        buffer = io.BytesIO()
                        annotated.save(buffer, "PNG")
                        try:
                            incident["evidence_key"] = save_evidence(buffer.getvalue(), "image/png", ".png")
                        except (OSError, KeyError, ValueError):
                            st.warning(t("Evidence could not be saved."))
                    store.record_incident(report, incident)
                    saved = incident
                register_observations(store, "Danger Zones",
                                      {**report, "annotated_key": saved.get("evidence_key")},
                                      [{"type": "Danger zone occupancy", "count": len(occupied)}],
                                      evidence_id=incident["id"], notify=admin)
            except (OSError, KeyError, ValueError, sqlite3.Error):
                LOG.error("Could not save danger-zone observations")
                st.error(t("The incident could not be saved. Please retry."))
    elif workers:
        st.success(t('No detected worker foot points are inside this polygon.'))
    else:
        st.warning(t('YOLO detected no workers. Verify occupancy directly before relying on this photo.'))
    for note in report["quality_notes"]:
        st.caption(t(note))


def _incident_register(store, *, admin=False):
    st.markdown('### ' + t('Incident register'))
    incidents = _read_workspace(store, "incidents")
    if not incidents:
        st.caption(t('Recorded danger-zone warnings appear here.'))
        return
    for incident in incidents:
        status = incident.get("review_status", "Pending Review") if incident["status"] == "Active" else incident["status"]
        with st.expander(f"{t(status)} · {incident['filename']} · {local_date(incident['created_at'])}"):
            st.write(t("{count} detected worker(s) in the polygon.", count=len(incident["workers_inside"])))
            st.caption(f"{t('Inspection')} {incident['inspection_id']} · {t(incident.get('review_status', 'Pending Review'))}")
            st.json({"polygon_percent": incident["polygon_percent"], "workers_inside": incident["workers_inside"]},
                    expanded=False)
            if admin and incident.get("evidence_key") and st.button(t("Show saved evidence"), key=f"evidence-{incident['id']}"):
                from src.platform_views import _show_private_photo
                _show_private_photo(incident["evidence_key"])
            if incident.get("reviewer"):
                st.caption(f"{t('Reviewer')} · {incident['reviewer']} · {local_date(incident['reviewed_at'])}")
            if incident["status"] == "Active":
                if admin and status == "Pending Review":
                    with st.form(f"confirm-incident-{incident['id']}"):
                        reviewer = st.text_input(t("Reviewer"), max_chars=120)
                        if st.form_submit_button(t("Confirm after review")):
                            try:
                                if store.confirm_incident(incident["id"], reviewer):
                                    st.rerun()
                                st.info(t("This record changed. Reload the page and retry."))
                            except ValueError as error:
                                st.error(t(str(error)))
                if st.button(t("Mark resolved"), key=f"resolve-{incident['id']}"):
                    try:
                        store.resolve_incident(incident["id"])
                        st.rerun()
                    except (OSError, sqlite3.Error):
                        LOG.exception("Could not resolve safety incident")
                        st.error(t('The incident could not be updated. Please retry.'))
            else:
                st.caption(f"{t('Resolved')} {local_date(incident['resolved_at'])}")


def risk_page(store):
    _header(t("Site operations"), t("Daily risk assessment"), t("Record hazards, prioritize corrective actions and track inspection deadlines."))
    today = qyzylorda_today()
    with st.expander(t("Add a risk issue"), expanded=True):
        with st.form("risk-form", clear_on_submit=True):
            description = st.text_area(t("Description"), max_chars=500)
            category = st.selectbox(t("Hazard category"), tuple(ACTIONS), format_func=t)
            st.caption(t('Score each factor from 1 (lowest) to 5 (highest).'))
            severity_col, likelihood_col, exposure_col = st.columns(3)
            severity = severity_col.number_input(t("Severity"), 1, 5, 3)
            likelihood = likelihood_col.number_input(t("Likelihood"), 1, 5, 3)
            exposure = exposure_col.number_input(t("Exposure"), 1, 5, 3)
            status_col, due_col = st.columns(2)
            status = status_col.selectbox(t("Inspection status"), STATUSES, format_func=t)
            due = due_col.date_input(t("Due date"), today)
            if st.form_submit_button(t("Save issue"), type="primary", disabled=store is None):
                try:
                    store.add_risk(RiskIssue.create(description, category, severity, likelihood, exposure, status, due))
                    st.success(t('Risk issue saved.'))
                except ValueError as error:
                    st.error(t(str(error)))
                except (OSError, sqlite3.Error):
                    LOG.exception("Could not add risk issue")
                    st.error(t('The issue could not be saved. Please retry.'))

    issues = _read_workspace(store, "risks")
    open_issues = [issue for issue in issues if issue.status != "Closed"]
    _metrics([
        (t("Critical issues"), sum(issue.priority == "Critical" for issue in open_issues), "Score 75–125", "red"),
        (t("High-risk issues"), sum(issue.priority == "High" for issue in open_issues), "Score 40–74", "orange"),
        (t("Overdue inspections"), sum(issue.overdue(today) for issue in open_issues), "Pending or in progress", "orange"),
    ])
    st.caption(t('Risk score = severity × likelihood × exposure. Low 1–14 · Moderate 15–39 · High 40–74 · Critical 75–125.'))
    st.markdown('### ' + t('Open risk distribution'))
    _risk_chart(open_issues)
    if not issues:
        return
    st.markdown('### ' + t('Risk register'))
    st.dataframe([
        {t("Issue"): issue.description, t("Hazard"): t(issue.category), t("Score"): issue.score, t("Priority"): t(issue.priority),
         t("Status"): t(issue.status), t("Due"): issue.due_date.isoformat(), t("Overdue"): issue.overdue(today),
         t("Corrective action"): t(ACTIONS[issue.category])}
        for issue in issues
    ], hide_index=True, width="stretch")
    by_id = {issue.id: issue for issue in issues}
    with st.expander(t("Update inspection status")):
        chosen = st.selectbox(t("Risk issue"), tuple(by_id), format_func=lambda key: f"{by_id[key].description} · {key[:8]}")
        updated = st.selectbox(t("New status"), STATUSES, index=STATUSES.index(by_id[chosen].status), key=f"status-{chosen}", format_func=t)
        if st.button(t("Update status"), disabled=updated == by_id[chosen].status):
            try:
                store.set_risk_status(chosen, updated)
                st.rerun()
            except (OSError, sqlite3.Error):
                LOG.exception("Could not update risk issue")
                st.error(t('The risk status could not be updated. Please retry.'))


def equipment_page():
    _header(t("Site operations"), t("Equipment health"), t("Compare sample sensor readings with demonstration thresholds."))
    st.info(t('Simulated data. Readings and thresholds are illustrative. There is no Caterpillar sensor integration or validated predictive maintenance.'))
    st.caption(t('Normal = zero flags · Watch = one flag · Service review = two or more flags. Engine hours are shown for context. Values at a limit are within range.'))
    fleet = equipment_snapshot()
    for tab, item in zip(st.tabs([t(item["equipment"]) for item in fleet]), fleet):
        with tab:
            from scripts.fetch_model import ROOT
            st.image(str(ROOT / "assets/equipment" / (item["equipment"].lower() + ".png")), width=400)
            tone = {"Normal": "green", "Watch": "orange", "Service review": "red"}[item["status"]]
            _metrics([(t("Simulated equipment status"), t(item["status"]), t("{count} flagged readings", count=item["anomalies"]), tone)])
            st.dataframe([
                {t("Sensor"): t(reading["sensor"]), t("Sample reading"): f"{reading['value']:g} {reading['unit']}",
                 t("Min"): "—" if reading["minimum"] is None else str(reading["minimum"]),
                 t("Max"): "—" if reading["maximum"] is None else str(reading["maximum"]),
                 t("Result"): t(reading["flag"]) if reading["flag"] else (t("Context only") if reading["sensor"] == "Engine hours" else t("Within range"))}
                for reading in item["readings"]
            ], hide_index=True, width="stretch")


def safety_reports_page(store, *, risk_rows=None):
    _header(t("Site operations"), t("Safety reports"), t("Export inspection evidence and a snapshot of the workspace."))
    reports = _history(store)
    latest = st.session_state.get("latest_inspection")
    if latest and all(row["inspection_id"] != latest["report"]["inspection_id"] for row in reports):
        reports.insert(0, latest["report"])
    by_id = {report["inspection_id"]: report for report in reports}
    if by_id:
        selection = st.selectbox(
            t("Include AI inspection"), (*by_id, None),
            format_func=lambda key: f"{by_id[key]['filename']} · {key[:8]}" if key else t("Workspace summary only"),
        )
    else:
        selection = None
        st.caption(t('Run an AI inspection to include detection evidence. A workspace-only report is available now.'))
    issues = _read_workspace(store, "risks")
    incidents = _read_workspace(store, "incidents")
    report = make_safety_report(by_id.get(selection), incidents, issues, equipment_snapshot(), qyzylorda_today())
    if hasattr(store, "records"):
        report["central_risks"] = store.records("risk") if risk_rows is None else risk_rows
        if risk_rows is not None:
            report["risk_assessment"] = [row for row in risk_rows if row.get("legacy_id")]
            report["risk_summary"] = {
                level: {"detected": sum(row["level"] == level and row["source"] != "Manual" for row in risk_rows),
                        "resolved": sum(row["level"] == level and row["status"] == "Resolved" for row in risk_rows)}
                for level in ("High", "Medium", "Low")
            }
            st.dataframe([{t("Risk level"): t(level), t("Detected"): counts["detected"],
                           t("Resolved"): counts["resolved"]}
                          for level, counts in report["risk_summary"].items()], hide_index=True)
        report["equipment_assessments"] = store.records("equipment-assessment")
        report["brand"] = "Qorgan-AI"
        report["language"] = st.session_state.get("locale", "en")
        report["labels"] = {key: t(label) for key, label in {
            "detection_results": "Detection results", "safety_incidents": "Safety incidents",
            "risk_assessment": "Risk assessment", "equipment": "Equipment",
            "recommendations": "Summary recommendations", "central_risks": "Central risk register",
        }.items()}
    _metrics([
        (t("Detection results"), "Included" if selection else "No photo", "Selected inspection", "navy"),
        (t("Safety incidents"), len(incidents), "Saved in this workspace", "orange"),
        (t("Risk issues"), len(issues), "Saved in this workspace", "navy"),
        (t("Equipment"), len(report["equipment"]), "Simulated equipment units", "navy"),
    ])
    st.markdown('### ' + t('Summary recommendations'))
    for recommendation in report["recommendations"]:
        if risk_rows is not None and recommendation == "Assign corrective actions for outstanding high and critical risks.":
            recommendation = "Assign corrective actions for outstanding high risks."
        st.write(f"• {t(recommendation)}")
    st.download_button(
        t("Download safety report"), report_json(report), file_name="qorgan-safety-report.json",
        mime="application/json", icon=":material/download:", on_click="ignore",
    )
