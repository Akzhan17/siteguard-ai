import json
import os
from hashlib import sha256

import streamlit as st

from scripts.fetch_model import MODEL_NAME
from src.i18n import LANGUAGES, t
from src.notifications import approved_recipients, deliver, eligible_risk, telegram_ready
from src.observations import display_level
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
    st.subheader(t("Telegram"))
    if not admin or not store:
        st.caption(t("Administrator access is required."))
        return
    token = os.getenv("QORGAN_TELEGRAM_TOKEN")
    recipients = approved_recipients()
    configured = bool(token and recipients)
    fingerprint = sha256(token.encode()).hexdigest() if token else None
    if st.button(t("Test bot connection"), disabled=not token):
        try:
            ready = telegram_ready(token)
        except (OSError, ValueError):
            ready = False
        st.session_state.telegram_connection = (fingerprint, ready)
    checked_key, ready = st.session_state.get("telegram_connection", (None, None))
    if not token:
        st.warning(t("Bot token missing"))
    elif checked_key != fingerprint:
        st.info(t("Bot connection not checked"))
    elif ready:
        st.success(t("Bot connection verified."))
    else:
        st.error(t("Bot connection failed."))
    st.write(f"{t('Approved recipients')} · {len(recipients)}")
    with st.expander(t("Telegram setup")):
        st.write(t("In BotFather, run /newbot. Ask approved recipients to start the bot. "
                   "Store the bot token and approved chat IDs in the host secret settings."))
        st.code("QORGAN_TELEGRAM_TOKEN\nQORGAN_TELEGRAM_CHAT_IDS\nQORGAN_WEBSITE_URL\nQORGAN_TELEGRAM_MEDIUM")
        st.caption(t("The website link and manual Medium-risk alerts are optional."))
        st.link_button("BotFather", "https://t.me/BotFather")

    config = store.get("settings", "telegram-alerts") or {}
    locale = config.get("locale", st.session_state.get("locale", "kk"))
    with st.form("telegram-alert-settings"):
        automatic = st.checkbox(t("Enable automatic High-risk alerts"), value=config.get("automatic", False))
        st.caption(t("New High-risk observations are sent with their current review status."))
        selected_locale = st.selectbox(t("Alert language"), tuple(LANGUAGES),
                                       index=tuple(LANGUAGES).index(locale), format_func=LANGUAGES.__getitem__)
        if st.form_submit_button(t("Save Telegram settings")):
            if automatic and not configured:
                st.warning(t("Configure Telegram before sending notifications."))
            else:
                settings = {"automatic": automatic, "locale": selected_locale}
                try:
                    if config:
                        store.revise("settings", config, settings)
                    elif not store.add("settings", settings, identifier="telegram-alerts"):
                        raise ValueError("This record changed. Reload the page and retry.")
                except ValueError as error:
                    st.warning(t(str(error)))
                else:
                    locale = selected_locale
                    st.success(t("Telegram settings saved."))

    risks = {risk["id"]: risk for risk in store.records("risk") if eligible_risk(risk)}
    projects = project_choices(store)
    pick = st.selectbox(t("Risk issue"), [None, *risks],
                        format_func=lambda key: f"{risks[key]['hazard']} · {t(display_level(risks[key]['level']))}" if key else "—")
    approved = st.checkbox(t("I authorize a message to the configured recipients"))
    send = st.button(t("Send selected alert"), disabled=not (pick and configured and approved))
    test = st.button(t("Send test notification"), disabled=not (configured and approved))
    if send or test:
        risk = risks.get(pick, {})
        try:
            result = deliver(store, risk, projects.get(risk.get("project_id"), {}).get("name"),
                             test=test, locale=locale)
            st.write([t(row["status"]) for row in result] or t("An unchanged alert or cooldown prevented delivery."))
        except ValueError as error:
            st.warning(t(str(error)))
    rows = store.records("notification")
    if rows:
        st.dataframe([{t("Status"): t(row["status"]), t("Risk issue"): row["risk_id"] or "—",
                       t("Source"): row["channel"], t("Sent at"): row["sent_at"]} for row in rows], hide_index=True)
