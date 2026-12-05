import pytest
from streamlit.testing.v1 import AppTest

from scripts.fetch_model import DEFAULT_PATH, ROOT
from src.database import InspectionStore


def test_app_dashboard_initializes_without_web_server(monkeypatch, tmp_path):
    db_path = tmp_path / "streamlit.sqlite3"
    monkeypatch.setenv("SITEGUARD_DB", str(db_path))
    monkeypatch.setenv("SITEGUARD_PUBLIC_DEMO", "1")
    app = AppTest.from_file(ROOT / "app.py", default_timeout=15).run()
    assert not app.exception
    assert app.session_state["history_scope"]
    assert app.session_state["locale"] == "kk"
    assert any("Белсенді қауіпсіздік оқиғалары" in element.body for element in app.get("html"))
    next(widget for widget in app.selectbox if widget.key == "locale").set_value("ru").run()
    assert app.session_state["locale"] == "ru"
    assert any("Активные инциденты безопасности" in element.body for element in app.get("html"))
    next(widget for widget in app.selectbox if widget.key == "locale").set_value("en").run()
    assert any("Active safety incidents" in element.body for element in app.get("html"))
    assert any("Open risk distribution" in element.value for element in app.markdown)
    assert db_path.exists()


def test_risk_form_saves_and_updates_sqlite(monkeypatch, tmp_path):
    db_path = tmp_path / "streamlit.sqlite3"
    monkeypatch.setenv("SITEGUARD_DB", str(db_path))

    def render():
        from src.database import InspectionStore
        from src.operations_views import risk_page
        risk_page(InspectionStore("test"))

    app = AppTest.from_function(render).run()
    assert not app.exception
    app.text_area[0].set_value("Inspect temporary guardrails")
    for number in app.number_input:
        number.set_value(5)
    app.button[0].click().run()
    assert not app.exception
    store = InspectionStore("test", db_path)
    assert store.risks()[0].score == 125
    assert store.risks()[0].priority == "Critical"
    assert store.risks()[0].status == "Pending"
    next(widget for widget in app.selectbox if widget.label == "New status").set_value("Closed").run()
    next(button for button in app.button if button.label == "Update status").click().run()
    assert not app.exception
    assert store.risks()[0].status == "Closed"


@pytest.mark.skipif(not DEFAULT_PATH.exists(), reason="Run python -m scripts.fetch_model for real CPU inference.")
def test_zone_page_records_real_detection_and_report_view_exports(monkeypatch, tmp_path):
    db_path = tmp_path / "streamlit.sqlite3"
    monkeypatch.setenv("SITEGUARD_DB", str(db_path))
    monkeypatch.setenv("SITEGUARD_DEVICE", "cpu")
    monkeypatch.delenv("SITEGUARD_MODEL", raising=False)

    def render_zone():
        import streamlit as st
        from scripts.fetch_model import ROOT
        from src.database import InspectionStore
        from src.images import decode_image
        from src.inspection import inspect_image
        from src.operations_views import danger_zone_page

        if "latest_inspection" not in st.session_state:
            image = decode_image((ROOT / "assets/sample_images/bridge.jpg").read_bytes())
            report, annotated = inspect_image(image, "bridge.jpg", 0.35)
            st.session_state.latest_inspection = {"original": image, "report": report, "annotated": annotated}
        danger_zone_page(InspectionStore("test"))

    zone = AppTest.from_function(render_zone, default_timeout=30).run()
    assert not zone.exception
    zone.radio[0].set_value("Use latest AI inspection")
    zone.text_area[0].set_value("0,0\n100,0\n100,100\n0,100")
    zone.run()
    assert not zone.exception
    assert len(zone.get("download_button")) == 1
    zone.run()
    assert not zone.exception
    store = InspectionStore("test", db_path)
    assert len(store.incidents()[0]["workers_inside"]) == store.list()[0]["summary"]["people"] > 0

    def render_reports():
        from src.database import InspectionStore
        from src.operations_views import safety_reports_page
        safety_reports_page(InspectionStore("test"))

    app = AppTest.from_function(render_reports).run()
    assert not app.exception
    assert len(app.get("download_button")) == 1
    assert any("active danger-zone incidents" in element.value for element in app.markdown)


def test_equipment_page_marks_the_three_sample_assets_as_simulated():
    def render():
        from src.operations_views import equipment_page
        equipment_page()

    app = AppTest.from_function(render).run()
    assert not app.exception
    assert [tab.label for tab in app.tabs] == ["Crane", "Bulldozer", "Excavator"]
    assert "Simulated data" in app.info[0].value


def test_admin_login_and_logout_clear_private_workflow_state(monkeypatch, tmp_path):
    monkeypatch.setenv("QORGAN_ADMIN_KEY", "test-operator-key")
    monkeypatch.setenv("SITEGUARD_DB", str(tmp_path / "private.sqlite3"))

    def render():
        import streamlit as st
        from src.platform_store import Workspace
        from src.platform_views import settings_page
        settings_page(Workspace("local"), st.session_state.get("admin_authorized", False))

    app = AppTest.from_function(render).run()
    app.text_input[0].set_value("wrong")
    app.button[0].click().run()
    assert "Access denied." in app.error[0].value
    app.text_input[0].set_value("test-operator-key")
    app.button[0].click().run()
    assert app.session_state["admin_authorized"]
    app.session_state["latest_inspection"] = {"private": True}
    next(button for button in app.button if button.label == "Lock workspace").click().run()
    assert "admin_authorized" not in app.session_state
    assert "latest_inspection" not in app.session_state


def test_public_catalogue_renders_without_private_records(monkeypatch, tmp_path):
    monkeypatch.setenv("SITEGUARD_DB", str(tmp_path / "public.sqlite3"))

    def render():
        from src.platform_store import Workspace
        from src.platform_views import construction_map
        construction_map(Workspace("demo"), admin=False)

    app = AppTest.from_function(render).run()
    assert not app.exception
    assert any("No verified project coordinates" in item.value for item in app.caption)
    assert any("risk levels are fictional" in item.value for item in app.caption)
    assert len(app.get("plotly_chart")) == 1
