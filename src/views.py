import base64
import html
import io
import logging
import os
import sqlite3
from collections import Counter, defaultdict
from hashlib import sha256

import plotly.graph_objects as go
import streamlit as st

from scripts.fetch_model import ROOT
from src.equipment import equipment_snapshot
from src.images import ImageError, decode_image
from src.inspection import inspect_image
from src.model_loader import ModelError
from src.reports import local_date, report_json
from src.risks import PRIORITIES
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
    st.sidebar.html("""
        <div class="sg-brand">
          <div class="sg-mark"><span class="sg-shield"></span></div>
          <div><b>SiteGuard <em>AI</em></b><small>Construction safety</small></div>
        </div>
        <div class="sg-region"><span></span> QYZYLORDA REGION, KZ</div>
    """)


def _header(section, title, subtitle):
    st.html(f"""
        <header class="sg-header">
          <div class="sg-kicker">{section}</div>
          <h1>{title}</h1>
          <p>{subtitle}</p>
        </header>
    """)


def _metrics(values):
    cards = []
    for label, value, message, tone in values:
        cards.append(f"""
            <div class="sg-metric {tone}">
              <span>{html.escape(label)}</span>
              <strong>{html.escape(str(value))}</strong>
              <small>{html.escape(message)}</small>
            </div>
        """)
    st.html('<div class="sg-metrics">' + "".join(cards) + "</div>")


def _status_tag(status):
    color = "#79d8aa" if status in ("Resolved", COMPLIANT) else (
        "#ffc185" if status in ("Active", REVIEW) else "#ff928b"
    )
    return f'<span class="sg-status" style="color:{color}">{html.escape(status)}</span>'


def _history(store):
    return _read_workspace(store, "list")


def _read_workspace(store, collection):
    if store is None:
        return []
    try:
        return getattr(store, collection)()
    except (OSError, sqlite3.Error):
        logging.exception("Could not read workspace records: %s", collection)
        st.warning("Some workspace records could not be read.")
        return []


def _ratio(numerator, denominator):
    return f"{numerator / denominator:.0%}" if denominator else "—"


def _plot(figure, *, height=250):
    figure.update_layout(
        height=height, margin=dict(l=5, r=8, t=8, b=10),
        font=dict(family="Arial, sans-serif", color="#d2d7dd", size=12),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
    )
    st.plotly_chart(figure, width="stretch", theme=None, config={"displayModeBar": False})


def _chart_status(distribution):
    if not sum(distribution.values()):
        st.html("""
          <div class="sg-empty-chart">
            <div class="sg-empty-ring" aria-hidden="true"></div>
            <strong>No worker data yet</strong>
            <span>Worker statuses appear after your first detection.</span>
          </div>
        """)
        return
    active = [(name, distribution[name], color) for name, color in zip(STATUSES, CHART_COLORS) if distribution[name]]
    figure = go.Figure(go.Pie(
        labels=[row[0] for row in active], values=[row[1] for row in active],
        marker=dict(colors=[row[2] for row in active]), hole=0.68, sort=False,
        textinfo="none", hovertemplate="%{label}<br>%{value} workers · %{percent}<extra></extra>",
    ))
    figure.update_layout(legend=dict(orientation="h", y=-0.02))
    _plot(figure)


def _chart_activity(reports):
    if not reports:
        st.html("""
          <div class="sg-empty-chart">
            <div class="sg-empty-activity" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div>
            <strong>No inspections yet</strong>
            <span>Completed inspections are grouped by local date.</span>
          </div>
        """)
        return
    dates = defaultdict(list)
    for report in reversed(reports):
        dates[local_date(report["created_at"]).split(" · ")[0]].append(report["summary"]["violations"])
    recent = list(dates)[-14:]
    figure = go.Figure([
        go.Bar(name="Inspections", x=recent, y=[len(dates[date]) for date in recent], marker_color="#8999ac"),
        go.Bar(name="Flagged workers", x=recent, y=[sum(dates[date]) for date in recent], marker_color="#db753a"),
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
              <small>{local_date(report['created_at'])} · {summary['people']} workers</small>
            </div>
            {_status_tag(summary['overall_status'])}
          </div>
        """)


def _risk_chart(open_issues):
    distribution = Counter(issue.priority for issue in open_issues)
    if not distribution:
        st.html('<div class="sg-empty-chart"><strong>No open risks</strong>'
                '<span>Risk issues appear here after they are saved.</span></div>')
        return
    priorities = PRIORITIES[::-1]
    figure = go.Figure(go.Bar(
        x=[distribution[priority] for priority in priorities], y=priorities, orientation="h",
        marker_color=["#ed7770", "#ec9357", "#ecc479", "#8fb2a5"],
        hovertemplate="%{y} · %{x} issues<extra></extra>",
    ))
    figure.update_yaxes(automargin=True, autorange="reversed")
    figure.update_xaxes(rangemode="tozero", gridcolor="#393e45", dtick=1 if max(distribution.values()) <= 8 else None)
    _plot(figure)


def _recent_events(reports, incidents):
    events = [(report["created_at"], report["filename"], report["summary"]["overall_status"],
               f"AI inspection · {report['summary']['people']} workers") for report in reports]
    for incident in incidents:
        info = f"Danger zone · {len(incident['workers_inside'])} workers inside"
        events.append((incident["created_at"], incident["filename"], "Active" if not incident["resolved_at"] else
                       "Recorded", info))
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
    issues = [issue for issue in _read_workspace(store, "risks") if issue.status != "Closed"]
    active = sum(incident["status"] == "Active" for incident in incidents)
    critical = sum(issue.priority == "Critical" for issue in issues)
    fleet = equipment_snapshot()
    normal = sum(item["status"] == "Normal" for item in fleet)
    summaries = [report["summary"] for report in reports]
    totals = Counter()
    distribution = Counter()
    for summary in summaries:
        totals.update({key: summary[key] for key in ("people", "compliant", "violations", "review")})
        distribution.update(summary["distribution"])

    _header("Safety workspace", "Safety overview", "Monitor construction inspections, incidents, risks and equipment.")
    _metrics([
        ("Workers detected", totals["people"], "Detections across saved inspections", "navy"),
        ("Potential PPE violations", totals["violations"], "Flagged for on-site verification", "red"),
        ("Active safety incidents", active, "Logged danger-zone incidents", "orange"),
        ("Critical risk issues", critical, "Open issues scoring 75 or higher", "red"),
        ("Equipment health", f"{normal}/{len(fleet)} normal", "Simulated sample fleet", "orange"),
    ])
    with st.container(key="dashboard_hero"):
        st.html(f"""
          <style>
            .st-key-dashboard_hero {{ --site-photo: url('{_hero_url()}'); }}
          </style>
          <div class="sg-hero-copy">
            <div class="sg-kicker">PHOTO INSPECTION</div>
            <h2>Smart Vision.<br>Safer Construction.<br>Protected Lives.</h2>
            <p>Upload a site photo to check for helmets and safety vests.</p>
          </div>
        """)
        st.page_link(inspection_page, label="Start an inspection", icon=":material/document_scanner:")
    st.markdown("### Inspection summary")
    _metrics([
        ("Images analyzed", len(reports), "Completed inspections", "navy"),
        ("Compliant workers", totals["compliant"], "Helmet and vest detected", "green"),
        ("Compliance ratio", _ratio(totals["compliant"], totals["people"]), "Compliant / all detected workers", "orange"),
    ])
    status_col, activity_col = st.columns(2)
    with status_col, st.container(key="status_panel"):
        st.markdown("### Worker safety status")
        _chart_status(distribution)
    with activity_col, st.container(key="activity_panel"):
        st.markdown("### Inspection activity")
        _chart_activity(reports)
    risk_col, events_col = st.columns(2)
    with risk_col, st.container(key="risk_panel"):
        st.markdown("### Open risk distribution")
        _risk_chart(issues)
    with events_col, st.container(key="events_panel"):
        st.markdown("### Recent safety events")
        if reports or incidents:
            _recent_events(reports, incidents)
        else:
            st.caption("Events appear after an inspection or incident is saved.")
    with st.container(key="recent_panel"):
        st.markdown("### Recent inspections")
        if reports:
            _recent_rows(reports[:5])
            st.page_link(history_page, label="View inspection history", icon=":material/history:")
        else:
            st.caption("Completed inspections will appear here.")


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
    st.caption(f"Inspection ID {identifier} · {report['model']} · {report['device'].upper()} · "
               f"{report['analysis_seconds']:.2f} s · confidence threshold {report['confidence_threshold']:.2f}")
    for note in report["quality_notes"]:
        st.warning(note)
    if not summary["people"]:
        st.warning("No workers were detected. Use a closer, well-lit photo for a worker-level assessment.")
    _metrics([
        ("Workers", summary["people"], "People detected", "navy"),
        ("Helmets", summary["helmets"], "Helmet detections", "green"),
        ("Safety vests", summary["vests"], "Vest detections", "navy"),
        ("Potential violations", summary["violations"], "Flagged workers", "red"),
        ("Manual review", summary["review"], "Workers with unresolved status", "orange"),
    ])
    if report["workers"]:
        st.markdown("#### Worker assessment")
        st.caption("Missing PPE indicates a potential violation. Verify flags and uncertain results on site.")
        for worker in report["workers"]:
            confidence = worker["person"]["confidence"]
            st.html(f"""
              <div class="sg-worker">
                <strong>Worker {worker['worker_id']} <small>{confidence:.0%} confidence</small></strong>
                {_status_tag(worker['status'])}
                <span>Helmet · {html.escape(worker['helmet'])}</span>
                <span>Vest · {html.escape(worker['vest'])}</span>
                {f"<small>{html.escape(worker['reason'])}</small>" if worker['reason'] else ""}
              </div>
            """)
    if report["detections"]:
        with st.expander("Detection confidence and bounding boxes"):
            st.caption("Scores show model confidence for individual detections.")
            st.dataframe([
                {"Detection": item["label"], "Confidence": f"{item['confidence']:.1%}",
                 "Bounding box (x₁, y₁, x₂, y₂)": ", ".join(f"{value:.0f}" for value in item["box"])}
                for item in report["detections"]
            ], hide_index=True, width="stretch")
    st.download_button(
        "Download JSON report", report_json(report), file_name=f"siteguard-{identifier}.json",
        mime="application/json", icon=":material/download:", on_click="ignore", key=f"download-{key}",
    )


def download_image(image, filename, *, key):
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    st.download_button("Download annotated image", buffer.getvalue(), file_name=filename,
                       mime="image/png", icon=":material/download:", on_click="ignore", key=f"png-{key}")


def inspection_page(store):
    _header("Safety workspace", "AI inspection", "Screen a construction photo for workers, helmets and safety vests.")
    controls, preview = st.columns([1, 1.18], gap="medium")
    with controls, st.container(key="upload_panel"):
        st.markdown("### Select an image")
        source = st.radio("Image source", ("Upload a photo", "Use a sample"), horizontal=True)
        data, filename = None, None
        if source == "Upload a photo":
            upload = st.file_uploader("Construction photo", type=["jpg", "jpeg", "png"], help="12 MB maximum.")
            if upload is not None:
                data, filename = upload.getvalue(), upload.name.replace("\\", "/").rsplit("/", maxsplit=1)[-1]
        else:
            available = {label: fname for label, fname in SAMPLES.items() if (ASSETS / "sample_images" / fname).is_file()}
            if available:
                sample = st.selectbox("Sample photograph", tuple(available))
                filename = available[sample]
                data = (ASSETS / "sample_images" / filename).read_bytes()
            else:
                st.info("Sample photos are unavailable. Switch to Upload a photo and choose a JPG or PNG.")
        threshold = st.slider(
            "Confidence threshold", min_value=0.10, max_value=0.90, value=0.35, step=0.05, format="%.2f",
            help="Higher thresholds suppress weaker detections and may miss equipment.",
        )
        image = None
        if data is not None:
            try:
                image = decode_image(data)
            except ImageError as error:
                st.error(str(error))
        signature = (sha256(data).hexdigest(), filename, threshold) if image is not None else None
        last = st.session_state.get("latest_inspection")
        current = last if signature is not None and last and last["signature"] == signature else None
        analyze = st.button("Analyze Safety", type="primary", icon=":material/search:",
                            width="stretch", disabled=image is None or current is not None)
        if current:
            st.caption("This image and threshold have already been analyzed.")
    with preview, st.container(key="preview_panel"):
        st.markdown("### Image preview")
        if image is not None:
            st.image(image, caption=filename, width="stretch")
        else:
            st.html("""
              <div class="sg-preview">
                <div class="sg-image-icon" aria-hidden="true">▧</div>
                <strong>No photo selected</strong>
                <span>Upload a JPG or PNG, or choose a sample.</span>
              </div>
            """)
    if analyze:
        try:
            with st.spinner("Analyzing workers and protective equipment…", show_time=True):
                report, annotated = inspect_image(image, filename, threshold)
                current = {"signature": signature, "report": report, "annotated": annotated,
                           "original": image, "saved": False}
                st.session_state.latest_inspection = current
                if store:
                    store.save(report)
                    current["saved"] = True
            st.rerun()
        except ModelError as error:
            st.error(str(error))
        except (OSError, sqlite3.Error):
            logging.exception("Could not save this inspection")
    if current:
        if store and not current["saved"]:
            st.warning("The inspection is ready. Saving to history failed.")
            if st.button("Retry saving"):
                try:
                    store.save(current["report"])
                    current["saved"] = True
                    st.rerun()
                except (OSError, sqlite3.Error):
                    logging.exception("Could not retry saving this inspection")
        st.markdown("### Inspection results")
        original_col, annotated_col = st.columns(2)
        original_col.image(image, caption="Original photo", width="stretch")
        annotated_col.image(current["annotated"], caption="AI annotations", width="stretch")
        st.caption("Worker outlines show the assessment. Green helmet and blue vest boxes show detected PPE. "
                   "Coral PPE boxes show possible missing equipment.")
        download_image(current["annotated"], f"siteguard-{current['report']['inspection_id']}.png", key="ppe")
        _report_details(current["report"], key="current")


def history_page(store, inspection_page):
    _header("Safety workspace", "Inspection history", "Open, compare or remove saved inspection reports.")
    if os.getenv("SITEGUARD_PUBLIC_DEMO") == "1":
        st.caption("Public demo history is scoped to this live browser session.")
    reports = _history(store)
    if not reports:
        with st.container(key="history_empty"):
            st.markdown("### No saved inspections")
            st.write("Analyze a construction photo to create your first report.")
            st.page_link(inspection_page, label="Go to AI Inspection", icon=":material/document_scanner:")
        return
    by_id = {report["inspection_id"]: report for report in reports}

    def title(identifier):
        report = by_id[identifier]
        return f"{report['filename']} · {local_date(report['created_at'])} · {identifier[:8]}"

    with st.container(key="history_details"):
        chosen = st.selectbox("Open inspection", tuple(by_id), format_func=title)
        _report_details(by_id[chosen], key="history")
        with st.expander("Remove this inspection"):
            confirm = st.checkbox("Confirm removal from history", key=f"confirm-{chosen}")
            if st.button("Delete inspection", disabled=not confirm, icon=":material/delete:", key=f"delete-{chosen}"):
                try:
                    store.delete(chosen)
                    latest = st.session_state.get("latest_inspection")
                    if latest and latest["report"]["inspection_id"] == chosen:
                        del st.session_state.latest_inspection
                    st.rerun()
                except (OSError, sqlite3.Error):
                    logging.exception("Could not delete inspection")
                    st.error("The report could not be deleted. Please retry.")
    with st.container(key="compare_panel"):
        st.markdown("### Compare inspections")
        if len(by_id) < 2:
            st.caption("Save two inspections to compare worker counts and PPE outcomes.")
            return
        selected = st.multiselect("Select up to four reports", tuple(by_id), max_selections=4, format_func=title)
        if len(selected) >= 2:
            rows = []
            for identifier in selected:
                summary = by_id[identifier]["summary"]
                rows.append({
                    "Inspection": title(identifier), "Workers": summary["people"],
                    "Helmets": summary["helmets"], "Vests": summary["vests"],
                    "Compliant": summary["compliant"], "Flagged": summary["violations"],
                    "Manual review": summary["review"],
                    "Compliance ratio": _ratio(summary["compliant"], summary["people"]),
                })
            st.dataframe(rows, width="stretch", hide_index=True)


def about_page():
    _header("Project", "About SiteGuard AI", "A construction safety prototype for Qyzylorda Region, Kazakhstan.")
    left, right = st.columns(2, gap="medium")
    with left, st.container(key="project_panel"):
        st.markdown("""
### Construction safety, one photo at a time

Site teams rely on manual checks to spot missing PPE. SiteGuard AI screens site photos and gives
managers a report they can verify and share.

#### Who it serves

Construction companies, site managers, safety officers, engineers and infrastructure supervisors.

#### Competition

INNOFEST QYZYLORDA 2026 · Construction Digital Solutions
        """)
    with right, st.container(key="method_panel"):
        st.markdown("""
### How the AI works

A pretrained YOLOv8s model locates people, helmets and safety vests. SiteGuard AI matches those
detections to head and torso regions. Overlapping or weak evidence can require manual review.

#### Application stack

Python · Ultralytics YOLO · OpenCV · Pillow · Streamlit · Plotly · SQLite

#### What the team built

Image validation, worker-level PPE association, annotated results, reports, history and the dashboard.
        """)
    with st.container(key="roadmap_panel"):
        st.markdown("""
### Roadmap

- Validate the model against representative images from construction sites in Kazakhstan.
- Extend photo inspections to video, CCTV and multiple cameras.
- Explore verified alerts, site-level safety trends and construction management integrations.
        """)
