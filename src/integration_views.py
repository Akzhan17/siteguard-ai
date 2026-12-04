import json
import os

import streamlit as st

from scripts.fetch_model import MODEL_NAME
from src.i18n import t
from src.notifications import deliver
from src.platform_views import choose_project, project_choices
from src.service_client import ServiceError, service_call
from src.views import _header


def video_panel(store, admin):
    with st.expander(t("Recorded video inspection")):
        if not admin or not os.getenv("QORGAN_AI_URL"):
            st.caption(t("Recorded video requires administrator access and a configured inference service."))
            return
        project = choose_project(store, "video-project")
        video = st.file_uploader(t("Upload video"), type=["mp4"], key="video-upload")
        model = st.selectbox(t("Model version"), (MODEL_NAME,))
        mode = st.selectbox(t("Analysis mode"), ("PPE", "PPE + Danger zone"), format_func=t)
        zone = st.text_area(t("Polygon vertices"), "20,40\n80,40\n80,90\n20,90", max_chars=300,
                            key="video-polygon") if mode == "PPE + Danger zone" else None
        if video:
            st.video(video)
        if st.button(t("Submit video"), disabled=video is None):
            try:
                if video.size > 48_000_000:
                    raise ServiceError("Upload exceeds the size limit.")
                query = {"filename": video.name, "model": model, "mode": mode, "locale": st.session_state.get("locale", "kk")}
                if zone:
                    query["zone"] = zone
                if project:
                    query["project_id"] = project
                st.session_state.video_job = service_call("/api/v1/inspect/video", query=query,
                                                          data=video.getvalue(), media="video/mp4")
                st.session_state.pop("video_result", None)
            except ServiceError as error:
                st.error(t(str(error)))
        job = st.session_state.get("video_job")
        if job:
            _video_progress(job["status"] in ("queued", "running"))
        reports = store.records("video-inspection") if store else []
        report = st.session_state.get("video_result")
        known = {row["job_id"]: row for row in reports}
        if report:
            known[report["job_id"]] = report
        if known:
            identifier = st.selectbox(t("Video inspection"), tuple(known),
                                      format_func=lambda key: f"{known[key]['filename']} · {key[:8]}")
            report = known[identifier]
            st.caption(t("Video totals count frame observations. Unique workers and compliance rates are unavailable."))
            st.write({t("Sampled frames"): report["sampled_frames"],
                      t("Detection observations"): report["detection_observations"],
                      t("Potential PPE violations"): report["potential_ppe_observations"]})
            if report["events"]:
                st.dataframe([{t("Timestamp (seconds)"): event["timestamp_seconds"], t("Category"): t(event["type"]),
                               t("Observations"): event.get("potential_violations", len(event.get("workers_inside", []))),
                               t("Status"): t(event.get("review_status", "Pending Review"))}
                              for event in report["events"]], hide_index=True)
            st.download_button(t("Download JSON report"), json.dumps(report, ensure_ascii=False, indent=2),
                               "qorgan-video.json", "application/json")
            if st.button(t("Load annotated video")):
                try:
                    result = service_call(f"/api/v1/jobs/{identifier}/video", binary=True)
                    st.video(result)
                    st.download_button(t("Download annotated video"), result, "qorgan-annotated.mp4", "video/mp4")
                except ServiceError as error:
                    st.error(t(str(error)))


def _video_progress(poll):
    @st.fragment(run_every=2 if poll else None)
    def progress():
        job = st.session_state.video_job
        try:
            if poll and job["status"] in ("queued", "running"):
                identifier = job["id"]
                updated = service_call(f"/api/v1/jobs/{identifier}")
                if updated["status"] == "complete":
                    st.session_state.video_result = service_call(f"/api/v1/jobs/{identifier}/result")
                st.session_state.video_job = updated
                if updated["status"] not in ("queued", "running"):
                    st.rerun()
                job = updated
        except ServiceError as error:
            st.error(t(str(error)))
            if st.button(t("Dismiss video job")):
                st.session_state.pop("video_job", None)
                st.rerun()
        st.progress(job["progress"], text=t(job["status"]))
        if job.get("error"):
            st.warning(t(job["error"]))

    progress()


def alerts_page(store, admin):
    _header(t("Records"), t("Alerts & Notifications"), t("Reviewed risks and Telegram delivery history."))
    if not admin or not store:
        st.caption(t("Administrator access is required."))
        return
    risks = {risk["id"]: risk for risk in store.records("risk") if risk["human_verified"]
             and risk["status"] in ("Open", "In Progress")
             and (risk["level"] == "Critical" or risk["level"] == "High" and os.getenv("QORGAN_TELEGRAM_HIGH") == "1")}
    projects = project_choices(store)
    pick = st.selectbox(t("Risk issue"), [None, *risks],
                        format_func=lambda key: f"{risks[key]['hazard']} · {t(risks[key]['level'])}" if key else "—")
    send = st.button(t("Send selected alert"), disabled=pick is None)
    test = st.button(t("Send test notification"))
    if send or test:
        risk = risks.get(pick, {})
        try:
            result = deliver(store, risk, projects.get(risk.get("project_id"), {}).get("name"), test=test)
            st.write([t(row["status"]) for row in result] or t("An unchanged alert or cooldown prevented delivery."))
        except ValueError as error:
            st.warning(t(str(error)))
    rows = store.records("notification")
    if rows:
        st.dataframe([{t("Status"): t(row["status"]), t("Risk issue"): row["risk_id"] or "—",
                       t("Source"): row["channel"], t("Sent at"): row["sent_at"]} for row in rows], hide_index=True)
