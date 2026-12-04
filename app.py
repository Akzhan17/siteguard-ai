import logging
import os
import sqlite3
from uuid import uuid4

import streamlit as st

from src.database import InspectionStore
from src.operations_views import danger_zone_page, equipment_page, risk_page, safety_reports_page
from src.views import about_page, dashboard_page, history_page, inspection_page, sidebar_brand, styles

st.set_page_config(
    page_title="SiteGuard AI · Construction Safety", page_icon=":material/health_and_safety:",
    layout="wide", initial_sidebar_state="auto",
)
styles()
sidebar_brand()

if os.getenv("SITEGUARD_PUBLIC_DEMO") == "1":
    if "history_scope" not in st.session_state:
        st.session_state.history_scope = uuid4().hex
    scope = st.session_state.history_scope
    st.sidebar.caption("Demo workspace · export reports before leaving.")
else:
    scope = "local"

try:
    store = InspectionStore(scope)
except (OSError, sqlite3.Error):
    logging.exception("Inspection history is unavailable")
    store = None
    st.warning("Inspection history is unavailable. You can still run an inspection and download the report.")


def dashboard():
    dashboard_page(store, inspection_route, history_route)


def inspection():
    inspection_page(store)


def history():
    history_page(store, inspection_route)


def danger_zones():
    danger_zone_page(store)


def risks():
    risk_page(store)


def safety_reports():
    safety_reports_page(store)


inspection_route = st.Page(inspection, title="AI Inspection", icon=":material/document_scanner:", url_path="inspection")
history_route = st.Page(history, title="Inspection History", icon=":material/history:", url_path="history")

navigation = st.navigation({
    "Workspace": [
        st.Page(dashboard, title="Dashboard", icon=":material/dashboard:", default=True),
        inspection_route,
        st.Page(danger_zones, title="Danger Zones", icon=":material/warning:", url_path="danger-zones"),
        st.Page(risks, title="Daily Risk Assessment", icon=":material/checklist:", url_path="risk-assessment"),
        st.Page(equipment_page, title="Equipment Health", icon=":material/construction:", url_path="equipment"),
    ],
    "Records": [
        st.Page(safety_reports, title="Safety Reports", icon=":material/summarize:", url_path="reports"),
        history_route,
    ],
    "Project": [
        st.Page(about_page, title="About SiteGuard AI", icon=":material/info:", url_path="about"),
    ],
})
navigation.run()
