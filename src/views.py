import base64
import html
import io
import logging
import os
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256

import plotly.graph_objects as go
import streamlit as st

from scripts.fetch_model import ROOT
from src.equipment import equipment_snapshot
from src.images import ImageError, decode_image
from src.i18n import t
from src.inspection import inspect_image
from src.model_loader import ModelError
from src.observations import RISK_LEVELS, display_level, register_photo
from src.reports import LOCAL_ZONE, local_date, report_json
from src.safety import COMPLIANT, REVIEW, STATUSES

ASSETS = ROOT / "assets"
SAMPLES = {
    "Earthworks": "earthworks.jpg",
    "Workers on steel beams": "beams.jpg",
    "Wood framing": "framing.jpg",
    "Bridge foundation": "bridge.jpg",
    "Steel erection": "steel.jpg",
    "Site work in hot weather": "heatwave.jpg",
}
CHART_COLORS = ["#168366", "#d85f4d", "#b83b49", "#802942", "#da932b"]


@st.cache_data(show_spinner=False)
def _hero_url() -> str:
    image = ASSETS / "dashboard.jpg"
    if image.is_file():
        return "data:image/jpeg;base64," + base64.b64encode(image.read_bytes()).decode("ascii")
    return ""


def styles():
    st.html(ASSETS / "siteguard.css")


def sidebar_brand():
    st.sidebar.html(f"""
        <div class="sg-brand">
          <div class="sg-mark"><span class="sg-shield"></span></div>
          <div><b>Qorgan-<em>AI</em></b><small>{t("Intelligent Construction Safety & Monitoring Platform")}</small></div>
        </div>
        <div class="sg-region"><span></span> {t("QYZYLORDA REGION, KZ")}</div>
    """)


def _header(section, title, subtitle):
    st.html(f"""
        <header class="sg-header">
          <div class="sg-kicker">{html.escape(section)}</div>
          <h1>{html.escape(title)}</h1>
          <p>{html.escape(subtitle)}</p>
        </header>
    """)


def _metrics(values):
    cards = []
    for label, value, message, tone in values:
        cards.append(f"""
            <div class="sg-metric {tone}">
              <span>{html.escape(label)}</span>
              <strong>{html.escape(t(str(value)))}</strong>
              <small>{html.escape(t(message))}</small>
            </div>
        """)
    st.html('<div class="sg-metrics">' + "".join(cards) + "</div>")


def _status_tag(status):
    color = "#79d8aa" if status in ("Resolved", COMPLIANT) else (
        "#ffc185" if status in ("Active", REVIEW) else "#ff928b"
    )
    return f'<span class="sg-status" style="color:{color}">{html.escape(t(status))}</span>'


def _history(store):
    return _read_workspace(store, "list")


def _read_workspace(store, collection):
    if store is None:
        return []
    try:
        return getattr(store, collection)()
    except (OSError, sqlite3.Error):
        logging.exception("Could not read workspace records: %s", collection)
        st.warning(t('Some workspace records could not be read.'))
        return []


def _ratio(numerator, denominator):
    return f"{numerator / denominator:.0%}" if denominator else "—"


def _plot(figure, *, height=250):
    figure.update_layout(
        height=height, margin=dict(l=5, r=8, t=45 if figure.layout.title.text else 8, b=10),
        font=dict(family="Arial, sans-serif", color="#d2d7dd", size=12),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    )
    st.plotly_chart(figure, width="stretch", theme=None, config={"displayModeBar": False})


def _chart_status(distribution):
    if not sum(distribution.values()):
        st.html(f"""
          <div class="sg-empty-chart">
            <div class="sg-empty-ring" aria-hidden="true"></div>
            <strong>{t("No worker data yet")}</strong>
            <span>{t("Worker statuses appear after your first detection.")}</span>
          </div>
        """)
        return
    active = [(name, distribution[name], color) for name, color in zip(STATUSES, CHART_COLORS) if distribution[name]]
    figure = go.Figure(go.Pie(
        labels=[t(row[0]) for row in active], values=[row[1] for row in active],
        marker=dict(colors=[row[2] for row in active]), hole=0.68, sort=False,
        textinfo="none", hovertemplate="%{label}<br>%{value} · %{percent}<extra></extra>",
    ))
    figure.update_layout(legend=dict(orientation="h", y=-0.02))
    _plot(figure)


def _chart_activity(reports):
    if not reports:
        st.html(f"""
          <div class="sg-empty-chart">
            <div class="sg-empty-activity" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div>
            <strong>{t("No inspections yet")}</strong>
            <span>{t("Completed inspections are grouped by local date.")}</span>
          </div>
        """)
        return
    dates = defaultdict(list)
    for report in reversed(reports):
        dates[local_date(report["created_at"]).split(" · ")[0]].append(report["summary"]["violations"])
    recent = list(dates)[-14:]
    figure = go.Figure([
        go.Bar(name=t("Inspections"), x=recent, y=[len(dates[date]) for date in recent], marker_color="#8999ac"),
        go.Bar(name=t("Flagged workers"), x=recent, y=[sum(dates[date]) for date in recent], marker_color="#db753a"),
    ])
    figure.update_layout(barmode="group", legend=dict(orientation="h", y=-0.18))
    figure.update_yaxes(rangemode="tozero", gridcolor="#393e45", nticks=4)
    _plot(figure)


def _recent_rows(reports):
    for report in reports:
        summary = report["summary"]
        st.html(f"""
          <div class="sg-recent">
            <div class="sg-file-icon" aria-hidden="true">▤</div>
            <div class="sg-recent-file">
              <strong>{html.escape(report['filename'])}</strong>
              <small>{local_date(report['created_at'])} · {summary['people']} {t('Workers')}</small>
            </div>
            {_status_tag(summary['overall_status'])}
          </div>
        """)


def _risk_chart(open_issues):
    distribution = Counter(display_level(issue.priority) if hasattr(issue, "priority") else display_level(issue["level"])
                           for issue in open_issues)
    if not distribution:
        st.html(f'<div class="sg-empty-chart"><strong>{t("No open risks")}</strong>'
                f'<span>{t("Risk issues appear here after they are saved.")}</span></div>')
        return
    priorities = RISK_LEVELS
    figure = go.Figure(go.Bar(
        x=[distribution[priority] for priority in priorities], y=[t(priority) for priority in priorities], orientation="h",
        marker_color=["#ff615f", "#ffac58", "#52d6a7"],
        hovertemplate="%{y} · %{x}<extra></extra>",
    ))
    figure.update_yaxes(automargin=True, autorange="reversed")
    figure.update_xaxes(rangemode="tozero", gridcolor="#393e45", dtick=1 if max(distribution.values()) <= 8 else None)
    _plot(figure)


def _recent_events(reports, incidents):
    events = [(report["created_at"], report["filename"], report["summary"]["overall_status"],
               f"{t('AI inspection')} · {report['summary']['people']} {t('Workers')}") for report in reports]
    for incident in incidents:
        info = f"{t('Workers inside zone')} · {len(incident['workers_inside'])}"
        status = "Recorded" if incident["resolved_at"] else incident.get("review_status", "Pending Review")
        events.append((incident["created_at"], incident["filename"], status, info))
        if incident["resolved_at"]:
            events.append((incident["resolved_at"], incident["filename"], "Resolved", "Danger-zone incident resolved"))
    for stamp, filename, status, detail in sorted(events, reverse=True)[:6]:
        st.html(f"""
          <div class="sg-recent">
            <div class="sg-recent-file"><strong>{html.escape(filename)}</strong>
              <small>{local_date(stamp)} · {html.escape(detail)}</small></div>
            {_status_tag(status)}
          </div>
        """)


def dashboard_page(store, inspection_page, history_page):
    reports = _history(store)
    incidents = _read_workspace(store, "incidents")
    projects, central, assessments, videos = {}, [], [], []
    if hasattr(store, "records"):
        from src.platform_views import project_choices
        projects = project_choices(store)
        registered = store.records("project")
        central = store.records("risk")
        assessments = store.records("equipment-assessment")
        videos = store.records("video-inspection")
        with st.expander(t("Analytics filters")):
            project_id = st.selectbox(t("Project"), [None, *projects], key="overview-project",
                                      format_func=lambda key: projects[key]["name"] if key else t("All projects"))
            interval = st.date_input(t("Inspection date range"), value=(), key="overview-date")
        def included(record, stamp="created_at"):
            created = datetime.fromisoformat(record[stamp]).astimezone(LOCAL_ZONE).date()
            return (not project_id or record.get("project_id") == project_id) and (
                not interval or interval[0] <= created <= interval[-1])
        by_inspection = {row["inspection_id"]: row for row in reports}
        reports = [row for row in reports if included(row)]
        videos = [row for row in videos if included(row)]
        central = [row for row in central if included(row)]
        assessments = [row for row in assessments if included(row)]
        incidents = [row for row in incidents if included(
            {**row, "project_id": by_inspection.get(row["inspection_id"], {}).get("project_id")})]
        _metrics([
            (t("Registered sites"), sum(not project_id or item["id"] == project_id for item in registered), "", "navy"),
            (t("Completed inspections"), len(reports) + len(videos), "", "navy"),
            (t("Open risks"), sum(row["status"] in ("Open", "In Progress") for row in central), "", "orange"),
            (t("Resolved"), sum(row["status"] == "Resolved" for row in central), "", "green"),
            (t("High-risk issues"), sum(display_level(row["level"]) == "High" and row["status"] in ("Open", "In Progress")
                                        for row in central), t("Reviewed open risks"), "orange"),
        ])
    issues = [issue for issue in _read_workspace(store, "risks") if issue.status != "Closed"]
    active = sum(incident["status"] == "Active" and incident.get("review_status") == "Confirmed" for incident in incidents)
    pending = sum(incident["status"] == "Active" and incident.get("review_status") != "Confirmed" for incident in incidents)
    high = sum(display_level(row["level"]) == "High" and row["status"] in ("Open", "In Progress") for row in central)
    if not hasattr(store, "records"):
        high = sum(display_level(issue.priority) == "High" for issue in issues)
    fleet = equipment_snapshot()
    normal = sum(item["status"] == "Normal" for item in fleet)
    summaries = [report["summary"] for report in reports]
    totals = Counter()
    distribution = Counter()
    for summary in summaries:
        totals.update({key: summary[key] for key in ("people", "compliant", "violations", "review")})
        distribution.update(summary["distribution"])

    _header(t("Safety workspace"), "Qorgan-AI", t("Intelligent Construction Safety & Monitoring Platform"))
    _metrics([
        (t("Workers detected"), totals["people"], "Detections across saved inspections", "navy"),
        (t("Potential PPE violations"), totals["violations"], "Flagged for on-site verification", "red"),
        (t("Active safety incidents"), active, "Logged danger-zone incidents", "orange"),
        (t("Zone observations awaiting review"), pending, "", "orange"),
        (t("High risk"), high, "Reviewed open risks", "red"),
        (t("Equipment health"), f"{normal}/{len(fleet)} {t('Normal')}", "Simulated sample fleet", "orange"),
    ])
    with st.container(key="dashboard_hero"):
        st.html(f"""
          <style>
            .st-key-dashboard_hero {{ --site-photo: url('{_hero_url()}'); }}
          </style>
          <div class="sg-hero-copy">
            <div class="sg-kicker">{t("PHOTO INSPECTION")}</div>
            <h2>{t("Smart Vision.")}<br>{t("Safer Construction.")}<br>{t("Protected Lives.")}</h2>
            <p>{t("Upload a site photo to check for helmets and safety vests.")}</p>
          </div>
        """)
        st.page_link(inspection_page, label=t("Start an inspection"), icon=":material/document_scanner:")
    st.markdown('### ' + t('Inspection summary'))
    _metrics([
        (t("Images analyzed"), len(reports), "Completed inspections", "navy"),
        (t("Compliant workers"), totals["compliant"], "Helmet and vest detected", "green"),
        (t("Compliance ratio"), _ratio(totals["compliant"], totals["people"]), "Compliant / all detected workers", "orange"),
    ])
    status_col, activity_col = st.columns(2)
    with status_col, st.container(key="status_panel"):
        st.markdown('### ' + t('Worker safety status'))
        _chart_status(distribution)
    with activity_col, st.container(key="activity_panel"):
        st.markdown('### ' + t('Inspection activity'))
        _chart_activity(reports)
    risk_col, events_col = st.columns(2)
    with risk_col, st.container(key="risk_panel"):
        st.markdown('### ' + t('Open risk distribution'))
        _risk_chart([*issues, *(row for row in central if row["status"] not in ("Resolved", "Rejected"))])
    with events_col, st.container(key="events_panel"):
        st.markdown('### ' + t('Recent safety events'))
        if reports or incidents:
            _recent_events(reports, incidents)
        else:
            st.caption(t('Events appear after an inspection or incident is saved.'))
    if central or assessments or reports:
        if central:
            trends = Counter((row["created_at"][:10], display_level(row["level"])) for row in central)
            days = sorted({item[0] for item in trends})
            st.markdown("### " + t("Risk trends"))
            _plot(go.Figure([go.Bar(name=t(level), x=days, y=[trends[day, level] for day in days])
                             for level in reversed(RISK_LEVELS)]))
            hazards = Counter(row["hazard"] for row in central)
            st.markdown("### " + t("Most frequent hazards"))
            _plot(go.Figure(go.Bar(x=list(hazards), y=list(hazards.values()), marker_color="#59ba9e")))
        if assessments:
            latest = {}
            for row in assessments:
                latest.setdefault(row["equipment_id"], row)
            condition = Counter(t(item["maintenance_priority"]) for item in latest.values())
            st.markdown("### " + t("Equipment condition distribution"))
            _plot(go.Figure(go.Pie(labels=list(condition), values=list(condition.values()), hole=.66)))
        linked = defaultdict(list)
        for row in reports:
            linked[row.get("project_id")].append(row["summary"])
        if linked:
            st.markdown("### " + t("Safety performance by site"))
            st.dataframe([{
                t("Project"): projects.get(key, {}).get("name", t("Unassigned")),
                t("Completed inspections"): len(rows),
                t("Potential violations"): sum(value["violations"] for value in rows),
                t("Compliance ratio"): _ratio(sum(value["compliant"] for value in rows), sum(value["people"] for value in rows)),
            } for key, rows in linked.items()], hide_index=True)
    with st.container(key="recent_panel"):
        st.markdown('### ' + t('Recent inspections'))
        if reports:
            _recent_rows(reports[:5])
            st.page_link(history_page, label=t("View inspection history"), icon=":material/history:")
        else:
            st.caption(t('Completed inspections will appear here.'))


def _report_details(report, *, key):
    summary = report["summary"]
    identifier = report["inspection_id"]
    st.html(f"""
      <div class="sg-report-meta">
        {_status_tag(summary['overall_status'])}
        <span>{html.escape(report['filename'])}</span>
        <span>{local_date(report['created_at'])} (Qyzylorda)</span>
      </div>
    """)
    st.caption(f"{t('Inspection ID')} {identifier} · {report['model']} · {report['device'].upper()} · "
               f"{report['analysis_seconds']:.2f} s · {t('Confidence threshold')} {report['confidence_threshold']:.2f}")
    for note in report["quality_notes"]:
        st.warning(t(note))
    if not summary["people"]:
        st.warning(t('No workers were detected. Use a closer, well-lit photo for a worker-level assessment.'))
    _metrics([
        (t("Workers"), summary["people"], "People detected", "navy"),
        (t("Helmets"), summary["helmets"], "Helmet detections", "green"),
        (t("Safety vests"), summary["vests"], "Vest detections", "navy"),
        (t("Potential violations"), summary["violations"], "Flagged workers", "red"),
        (t("Manual review"), summary["review"], "Workers with unresolved status", "orange"),
    ])
    if report["workers"]:
        st.markdown('#### ' + t('Worker assessment'))
        st.caption(t('Missing PPE indicates a potential violation. Verify flags and uncertain results on site.'))
        for worker in report["workers"]:
            confidence = worker["person"]["confidence"]
            st.html(f"""
              <div class="sg-worker">
                <strong>{t("Worker")} {worker['worker_id']} <small>{confidence:.0%} {t("Confidence")}</small></strong>
                {_status_tag(worker['status'])}
                <span>{t("Helmet")} · {html.escape(t(worker['helmet']))}</span>
                <span>{t("Safety vest")} · {html.escape(t(worker['vest']))}</span>
                {f"<small>{html.escape(' '.join(t(x + '.') for x in worker['reason'].rstrip('.').split('. ')))}</small>" if worker['reason'] else ""}
              </div>
            """)
    if report["detections"]:
        with st.expander(t("Detection confidence and bounding boxes")):
            st.caption(t('Scores show model confidence for individual detections.'))
            st.dataframe([
                {t("Detection"): t(item["label"]), t("Confidence"): f"{item['confidence']:.1%}",
                 t("Bounding box (x₁, y₁, x₂, y₂)"): ", ".join(f"{value:.0f}" for value in item["box"])}
                for item in report["detections"]
            ], hide_index=True, width="stretch")
    st.download_button(
        t("Download JSON report"), report_json({**report, "brand": "Qorgan-AI", "language": st.session_state.get("locale", "en"),
                                  "labels": {"workers": t("Workers"), "detections": t("Detection results"),
                                             "confidence": t("Confidence")}}), file_name=f"qorgan-{identifier}.json",
        mime="application/json", icon=":material/download:", on_click="ignore", key=f"download-{key}",
    )


def download_image(image, filename, *, key):
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    st.download_button(t("Download annotated image"), buffer.getvalue(), file_name=filename,
                       mime="image/png", icon=":material/download:", on_click="ignore", key=f"png-{key}")


def inspection_page(store, *, admin=False):
    _header(t("Safety workspace"), t("AI inspection"), t("Screen a construction photo for workers, helmets and safety vests."))
    project_id = None
    if hasattr(store, "records"):
        from src.platform_views import choose_project
        project_id = choose_project(store, "inspection-project")
    controls, preview = st.columns([1, 1.18], gap="medium")
    with controls, st.container(key="upload_panel"):
        st.markdown('### ' + t('Select an image'))
        source = st.radio(t("Image source"), ("Upload a photo", "Use a sample"), horizontal=True, format_func=t)
        data, filename = None, None
        if source == "Upload a photo":
            upload = st.file_uploader(t("Construction photo"), type=["jpg", "jpeg", "png"], help=t("12 MB maximum."))
            if upload is not None:
                data, filename = upload.getvalue(), upload.name.replace("\\", "/").rsplit("/", maxsplit=1)[-1]
        else:
            available = {label: fname for label, fname in SAMPLES.items() if (ASSETS / "sample_images" / fname).is_file()}
            if available:
                sample = st.selectbox(t("Sample photograph"), tuple(available), format_func=t)
                filename = available[sample]
                data = (ASSETS / "sample_images" / filename).read_bytes()
            else:
                st.info(t('Sample photos are unavailable. Switch to Upload a photo and choose a JPG or PNG.'))
        threshold = st.slider(
            t("Confidence threshold"), min_value=0.10, max_value=0.90, value=0.35, step=0.05, format="%.2f",
            help=t("Higher thresholds suppress weaker detections and may miss equipment."),
        )
        image = None
        if data is not None:
            try:
                image = decode_image(data)
            except ImageError as error:
                st.error(t(str(error)))
        signature = (sha256(data).hexdigest(), filename, threshold, project_id) if image is not None else None
        last = st.session_state.get("latest_inspection")
        current = last if signature is not None and last and last["signature"] == signature else None
        analyze = st.button(t("Analyze Safety"), type="primary", icon=":material/search:",
                            width="stretch", disabled=image is None or current is not None)
        if current:
            st.caption(t('This image and threshold have already been analyzed.'))
    with preview, st.container(key="preview_panel"):
        st.markdown('### ' + t('Image preview'))
        if image is not None:
            st.image(image, caption=filename, width="stretch")
        else:
            st.html(f"""
              <div class="sg-preview">
                <div class="sg-image-icon" aria-hidden="true">▧</div>
                <strong>{t("No photo selected")}</strong>
                <span>{t("Upload a JPG or PNG, or choose a sample.")}</span>
              </div>
            """)
    if analyze:
        try:
            with st.spinner(t('Analyzing workers and protective equipment…'), show_time=True):
                if admin and os.getenv("QORGAN_AI_URL"):
                    from src.service_client import ServiceError, service_call
                    from PIL import Image
                    try:
                        buffer = io.BytesIO()
                        image.save(buffer, "PNG")
                        response = service_call("/api/v1/inspect/image", query={"filename": filename, "threshold": threshold, "locale": st.session_state.get("locale", "en")},
                                                data=buffer.getvalue(), media="image/png")
                        report = response["report"]
                        annotated = Image.open(io.BytesIO(base64.b64decode(response["annotated_png"]))).convert("RGB")
                    except ServiceError as error:
                        raise ModelError(str(error)) from None
                else:
                    report, annotated = inspect_image(image, filename, threshold, st.session_state.get("locale", "en"))
                report.update(project_id=project_id, source_type="Demo photograph" if source == "Use a sample" else "Uploaded photograph")
                if admin and source == "Upload a photo":
                    from src.evidence import save_evidence
                    for key, evidence_image in (("original_key", image), ("annotated_key", annotated)):
                        try:
                            encoded = io.BytesIO()
                            evidence_image.save(encoded, "PNG")
                            report[key] = save_evidence(encoded.getvalue(), "image/png", ".png")
                        except (OSError, ValueError, KeyError):
                            st.warning(t("Evidence could not be saved."))
                current = {"signature": signature, "report": report, "annotated": annotated,
                           "original": image, "saved": False}
                st.session_state.latest_inspection = current
                if store:
                    store.save(report)
                    register_photo(store, report, notify=admin)
                    current["saved"] = True
            st.rerun()
        except ModelError as error:
            st.error(t(str(error)))
        except (OSError, sqlite3.Error):
            logging.exception("Could not save this inspection")
    if current:
        if store and not current["saved"]:
            st.warning(t('The inspection is ready. Saving to history failed.'))
            if st.button(t("Retry saving")):
                try:
                    store.save(current["report"])
                    register_photo(store, current["report"], notify=admin)
                    current["saved"] = True
                    st.rerun()
                except (OSError, sqlite3.Error):
                    logging.exception("Could not retry saving this inspection")
        st.markdown('### ' + t('Inspection results'))
        original_col, annotated_col = st.columns(2)
        original_col.image(image, caption=t("Original photo"), width="stretch")
        annotated_col.image(current["annotated"], caption=t("AI annotations"), width="stretch")
        st.caption(t('Worker outlines show the assessment. Green helmet and blue vest boxes show detected PPE. Coral PPE boxes show possible missing equipment.'))
        download_image(current["annotated"], f"qorgan-{current['report']['inspection_id']}.png", key="ppe")
        _report_details(current["report"], key="current")


def history_page(store, inspection_page, *, admin=False):
    _header(t("Safety workspace"), t("Inspection history"), t("Open, compare or remove saved inspection reports."))
    if os.getenv("SITEGUARD_PUBLIC_DEMO") == "1":
        st.caption(t('Public demo history is scoped to this live browser session.'))
    if hasattr(store, "records"):
        videos = {row["id"]: row for row in store.records("video-inspection")}
        if videos:
            from src.demo_view import show_demo_result

            with st.expander(t("Video inspection history")):
                selected = st.selectbox(t("Video inspection"), tuple(videos), format_func=lambda key: (
                    f"{videos[key]['filename']} · {local_date(videos[key]['created_at'])}"
                ))
                session = st.session_state.get("live_demo_result") or {}
                show_demo_result(videos[selected], session.get("video") if session.get("id") == selected else None)
    reports = _history(store)
    if not reports:
        with st.container(key="history_empty"):
            st.markdown('### ' + t('No saved inspections'))
            st.write(t('Analyze a construction photo to create your first report.'))
            st.page_link(inspection_page, label=t("Go to AI Inspection"), icon=":material/document_scanner:")
        return
    by_id = {report["inspection_id"]: report for report in reports}

    def title(identifier):
        report = by_id[identifier]
        return f"{report['filename']} · {local_date(report['created_at'])} · {identifier[:8]}"

    with st.container(key="history_details"):
        chosen = st.selectbox(t("Open inspection"), tuple(by_id), format_func=title)
        _report_details(by_id[chosen], key="history")
        if admin and by_id[chosen].get("annotated_key") and st.button(t("Show saved evidence")):
            from src.platform_views import _show_private_photo
            _show_private_photo(by_id[chosen]["annotated_key"])
        with st.expander(t("Remove this inspection")):
            confirm = st.checkbox(t("Confirm removal from history"), key=f"confirm-{chosen}")
            if st.button(t("Delete inspection"), disabled=not confirm, icon=":material/delete:", key=f"delete-{chosen}"):
                try:
                    store.delete(chosen)
                    latest = st.session_state.get("latest_inspection")
                    if latest and latest["report"]["inspection_id"] == chosen:
                        del st.session_state.latest_inspection
                    st.rerun()
                except (OSError, sqlite3.Error):
                    logging.exception("Could not delete inspection")
                    st.error(t('The report could not be deleted. Please retry.'))
    with st.container(key="compare_panel"):
        st.markdown('### ' + t('Compare inspections'))
        if len(by_id) < 2:
            st.caption(t('Save two inspections to compare worker counts and PPE outcomes.'))
            return
        selected = st.multiselect(t("Select up to four reports"), tuple(by_id), max_selections=4, format_func=title)
        if len(selected) >= 2:
            rows = []
            for identifier in selected:
                summary = by_id[identifier]["summary"]
                rows.append({
                    t("Inspection"): title(identifier), t("Workers"): summary["people"],
                    t("Helmets"): summary["helmets"], t("Vests"): summary["vests"],
                    t("Compliant"): summary["compliant"], t("Flagged"): summary["violations"],
                    t("Manual review"): summary["review"],
                    t("Compliance ratio"): _ratio(summary["compliant"], summary["people"]),
                })
            st.dataframe(rows, width="stretch", hide_index=True)


def about_page():
    _header(t("Project"), t("About Qorgan-AI"),
            t("A computer vision platform for construction safety and risk management."))
    st.caption("INNOFEST QYZYLORDA 2026 · " + t("Construction Digital Solutions"))
    left, right = st.columns(2, gap="medium")
    with left, st.container(key="project_panel"):
        st.subheader(t("Photo and video analysis"))
        st.write(t("Live Demo combines PPE and restricted-zone detection in uploaded recordings. "
                   "Photo inspection and zone checks are also available separately."))
    with right, st.container(key="method_panel"):
        st.subheader(t("Safety operations"))
        st.write(t("Safety observations go to Risk Management for classification and human review. "
                   "The workspace includes construction site mapping, equipment assessment, safety reports and optional Telegram alerts."))
