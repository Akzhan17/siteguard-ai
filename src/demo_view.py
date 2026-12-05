"""Streamlit entry point for bounded prerecorded video analysis."""
import os
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore

import streamlit as st

from scripts.fetch_model import ROOT
from services.video import DEMO_BYTES, demo_preview, inspect_video
from src.evidence import read_evidence, save_evidence
from src.i18n import t
from src.model_loader import ModelError
from src.observations import register_observations, risk_rules
from src.platform_views import choose_project
from src.reports import report_json
from src.views import _header
from src.zones import draw_zone, parse_polygon

DEMO_POLYGON = "20,40\n80,40\n85,92\n15,92"


@st.cache_resource
def _video_slot():
    return BoundedSemaphore(1)


def live_demo_page(store, *, admin=False):
    _header(t("Safety workspace"), t("Live Demo"), t("Analyze uploaded footage for PPE and restricted-zone occupancy."))
    st.caption(t("Prerecorded footage · MP4 up to 30 seconds, 20 MB, and 1920 pixels per side."))
    project = choose_project(store, "demo-project")
    upload = st.file_uploader(t("Upload video"), type=["mp4"], key="demo-upload")
    sample = st.checkbox(t("Use the licensed sample video"), disabled=upload is not None)
    vertices = st.text_area(t("Editable demo polygon preset"), DEMO_POLYGON, max_chars=300,
                            help=t("Enter one X,Y pair per line in perimeter order. Values are percentages from the top-left."))
    try:
        polygon = parse_polygon(vertices)
    except ValueError as error:
        st.error(t(str(error)))
        return
    if upload is not None:
        payload, filename = upload.getvalue(), upload.name.replace("\\", "/").rsplit("/", 1)[-1][:180]
    elif sample:
        sample_path = ROOT / "assets/construction-replay.mp4"
        payload, filename = sample_path.read_bytes(), sample_path.name
    else:
        return
    if len(payload) > DEMO_BYTES or payload[4:8] != b"ftyp":
        st.error(t("Choose an MP4 video smaller than 20 MB."))
        return
    locale = st.session_state.get("locale", "kk")
    digest = sha256(payload).hexdigest()
    identifier = sha256(repr((digest, polygon, project)).encode()).hexdigest()
    current = st.session_state.get("live_demo_result")
    matches = current and current["id"] == identifier and current["locale"] == locale
    with TemporaryDirectory(prefix="qorgan-demo-") as folder:
        source, target = Path(folder) / "upload.mp4", Path(folder) / "annotated.mp4"
        if st.session_state.get("demo_preview", (None,))[0] != digest:
            try:
                source.write_bytes(payload)
                st.session_state.demo_preview = (digest, demo_preview(source))
            except (OSError, ValueError) as error:
                st.error(t(str(error)) if isinstance(error, ValueError) else t("Video processing failed."))
                return
        preview = draw_zone(st.session_state.demo_preview[1], polygon, grid=True, locale=locale, red=True)
        st.image(preview, caption=t("First frame · restricted zone preview"), width="stretch")
        if st.button(t("Start Demo"), type="primary", disabled=bool(matches)):
            if not _video_slot().acquire(blocking=False):
                st.warning(t("Video analysis is busy. Try again shortly."))
                return
            try:
                if not source.exists():
                    source.write_bytes(payload)
                bar = st.progress(0, text=t("Analyzing video…"))
                rules = risk_rules(store)
                report = inspect_video(source, target, filename, .35, bar.progress, polygon, locale,
                                       demo=True, rules=rules)
                report.update(job_id=identifier, inspection_id=identifier, project_id=project)
                if target.stat().st_size > DEMO_BYTES:
                    raise ValueError("The annotated clip exceeds the 20 MB playback limit.")
                video = target.read_bytes()
                saved = store.get("video-inspection", identifier) if store else None
                if saved:
                    report["created_at"] = saved["created_at"]
                    report["annotated_key"] = saved.get("annotated_key")
                elif admin and store:
                    try:
                        report["annotated_key"] = save_evidence(video, "video/mp4", ".mp4")
                    except (ValueError, OSError, KeyError):
                        st.warning(t("Evidence could not be saved."))
                current = {"id": identifier, "locale": locale, "report": report, "video": video}
                st.session_state.live_demo_result = current
                matches = True
                if store:
                    store.add("video-inspection", report, identifier=identifier)
                    register_observations(store, "Live Demo", report, report["events"], notify=admin)
                bar.progress(100, text=t("Analysis complete"))
            except (ValueError, ModelError, OSError, subprocess.TimeoutExpired) as error:
                st.error(t(str(error)) if isinstance(error, (ValueError, ModelError)) else t("Video processing failed."))
            finally:
                _video_slot().release()
    if matches:
        show_demo_result(current["report"], current["video"])


def show_demo_result(report, video=None):
    if video is None and report.get("annotated_key"):
        try:
            video = read_evidence(report["annotated_key"], DEMO_BYTES)
        except (ValueError, OSError, KeyError):
            st.warning(t("Evidence could not be opened."))
    st.subheader(t("Annotated video"))
    events = report.get("events", [])
    if video:
        start = st.selectbox(t("Jump to event"), [None, *range(len(events))],
                             format_func=lambda index: t("Start of video") if index is None else (
                                 f"{events[index]['timestamp_seconds']:.1f} s · {t(events[index]['type'])}"
                             ), key=f"jump-{report['inspection_id']}")
        st.video(video, start_time=0 if start is None else events[start]["timestamp_seconds"])
        st.caption(t("The overlay shows counts and risk levels at the current playback position."))
        st.download_button(t("Download annotated video"), video, file_name="qorgan-demo.mp4", mime="video/mp4")
    if events:
        st.dataframe([{t("Timestamp (seconds)"): item["timestamp_seconds"], t("Category"): t(item["type"]),
                       t("Risk level"): t(item["level"]) if item.get("level") else "—",
                       t("Review status"): t(item.get("review_status", "Pending Review"))}
                      for item in events], hide_index=True)
    else:
        st.caption(t("No safety events were flagged in the sampled frames."))
    st.download_button(t("Download JSON report"), report_json(report), file_name="qorgan-demo.json",
                       mime="application/json", key=f"download-{report['inspection_id']}")
