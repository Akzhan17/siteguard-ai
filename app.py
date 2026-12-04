import hashlib
import logging
import os
from pathlib import Path
from uuid import uuid4

import streamlit as st

from scripts.fetch_model import ROOT
from src.i18n import LANGUAGES, t
from src.integration_views import alerts_page, video_panel
from src.operations_views import danger_zone_page, equipment_page, risk_page, safety_reports_page
from src.platform_store import Workspace
from src.platform_views import construction_map, dataset_page, equipment_register, review_register, settings_page
from src.views import about_page, dashboard_page, history_page, inspection_page, sidebar_brand, styles

st.set_page_config(
    page_title="Qorgan-AI — Intelligent Construction Safety & Monitoring Platform",
    page_icon=":material/health_and_safety:", layout="wide", initial_sidebar_state="auto",
)
styles()
if "locale" not in st.session_state:
    st.session_state.locale = "kk"
sidebar_brand()
st.sidebar.selectbox(t("Language"), tuple(LANGUAGES), format_func=LANGUAGES.__getitem__, key="locale")
key = os.getenv("QORGAN_ADMIN_KEY", "")
admin = bool(key) and st.session_state.get("admin_authorized") == hashlib.sha256(key.encode()).hexdigest()
if st.session_state.get("admin_authorized") and not admin:
    st.session_state.clear()
    st.rerun()
if not admin:
    if "history_scope" not in st.session_state:
        st.session_state.history_scope = uuid4().hex
    scope = st.session_state.history_scope
    st.sidebar.caption(t("Demo workspace · export reports before leaving."))
else:
    scope = "local"

try:
    demo_path = Path(os.getenv("SITEGUARD_DB", str(ROOT / "data" / "inspections.sqlite3"))) if not admin else None
    store = Workspace(scope, demo_path)
except Exception as error:
    logging.getLogger(__name__).error("Workspace initialization failed (%s)", type(error).__name__)
    store = None
    st.warning(t("Inspection history is unavailable. You can still run an inspection and download the report."))


def dashboard():
    dashboard_page(store, inspection_route, history_route)


def inspection():
    inspection_page(store, admin=admin)
    video_panel(store, admin)


def history():
    history_page(store, inspection_route, admin=admin)


def danger_zones():
    danger_zone_page(store, admin=admin)


def risks():
    review_register(store)
    with st.expander(t("Daily Risk Assessment")):
        risk_page(store)


def equipment():
    equipment_register(store, admin)
    with st.expander(t("Simulated equipment samples"), expanded=True):
        equipment_page()


def safety_reports():
    safety_reports_page(store)


def projects():
    construction_map(store, admin)


def datasets():
    dataset_page(store, admin)


def alerts():
    alerts_page(store, admin)


def settings():
    settings_page(store, admin)


inspection_route = st.Page(inspection, title=t("AI Inspection"), icon=":material/document_scanner:", url_path="inspection")
history_route = st.Page(history, title=t("Inspection History"), icon=":material/history:", url_path="history")

navigation = st.navigation({
    t("Workspace"): [
        st.Page(dashboard, title=t("Overview"), icon=":material/dashboard:", default=True),
        st.Page(projects, title=t("Kyzylorda Construction Map"), icon=":material/map:", url_path="construction-map"),
        inspection_route,
        st.Page(danger_zones, title=t("Danger Zones"), icon=":material/warning:", url_path="danger-zones"),
        st.Page(risks, title=t("Risk Management"), icon=":material/checklist:", url_path="risk-assessment"),
        st.Page(equipment, title=t("Equipment Health"), icon=":material/construction:", url_path="equipment"),
    ],
    t("Records"): [
        st.Page(datasets, title=t("Dataset & Model Evaluation"), icon=":material/analytics:", url_path="evaluation"),
        st.Page(alerts, title=t("Alerts & Notifications"), icon=":material/notifications:", url_path="alerts"),
        st.Page(safety_reports, title=t("Safety Reports"), icon=":material/summarize:", url_path="reports"),
        history_route,
    ],
    t("Project"): [
        st.Page(settings, title=t("Settings"), icon=":material/settings:", url_path="settings"),
        st.Page(about_page, title=t("About Qorgan-AI"), icon=":material/info:", url_path="about"),
    ],
})
navigation.run()
