import json
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from services.api import app
from src.evidence import read_evidence, save_evidence
from src.notifications import deliver
from src.platform_store import Workspace


def test_workspace_tokens_bind_jobs_in_memory_and_after_restart(monkeypatch, tmp_path):
    monkeypatch.setenv("SITEGUARD_DB", str(tmp_path / "scope.db"))
    monkeypatch.setenv("QORGAN_API_KEY", "primary")
    monkeypatch.setenv("QORGAN_WORKSPACE_TOKENS", json.dumps({"second": "secondary"}))
    Workspace("local").add("video-inspection", {"job_id": "saved"}, identifier="saved")
    with TestClient(app) as client:
        app.state.jobs["queued"] = dict(owner="local", status="queued", id="queued", progress=0)
        for job in ["saved", "queued"]:
            for suffix in ["", "/result", "/video"]:
                path = "/api/v1/jobs/" + job + suffix
                assert client.get(path).status_code == 401
                assert client.get(path, headers={"Authorization": "Bearer secondary"}).status_code == 404
            assert client.get("/api/v1/jobs/" + job, headers={"Authorization": "Bearer primary"}).status_code == 200


def test_private_evidence_keys_and_operator_test(monkeypatch, tmp_path):
    for key in ("..", ".env", "private/photo.png"):
        with pytest.raises(ValueError):
            read_evidence(key, 100)
    monkeypatch.setenv("QORGAN_TELEGRAM_TOKEN", "fake")
    monkeypatch.setenv("QORGAN_TELEGRAM_CHAT_IDS", "approved")
    response = MagicMock()
    response.__enter__.return_value.read.return_value = b'{"ok":true}'
    with patch("src.notifications.build_opener") as opener:
        send = opener.return_value.open
        send.return_value = response
        store = Workspace("local", tmp_path / "test.db")
        assert deliver(store, {}, None, test=True)[0]["status"] == "Sent"
        assert deliver(store, {}, None, test=True) == []
        assert json.loads(send.call_args.args[0].data)["chat_id"] == "approved"
        assert send.call_count == 1


def test_telegram_panel_requires_an_operator_and_saves_alert_settings(monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("QORGAN_TELEGRAM_TOKEN", "fake")
    monkeypatch.setenv("QORGAN_TELEGRAM_CHAT_IDS", "approved")
    path = tmp_path / "workspace.db"
    ui = AppTest.from_string(f"""
from pathlib import Path
import streamlit as st
from src.integration_views import alerts_page
from src.platform_store import Workspace

alerts_page(Workspace('local', Path({str(path)!r})), st.session_state.get('operator', False))
""")
    ui.run()
    assert not ui.exception and not ui.button
    ui.session_state["operator"] = True
    with patch("src.integration_views.telegram_ready", return_value=True) as connection:
        ui.run()
        assert ui.info[0].value == "Bot connection not checked"
        next(button for button in ui.button if button.label == "Test bot connection").click().run()
        connection.assert_called_once_with("fake")
        assert ui.success[0].value == "Bot connection verified."

    assert next(button for button in ui.button if button.label == "Send test notification").disabled
    next(box for box in ui.checkbox if box.label == "Enable automatic High-risk alerts").check()
    next(box for box in ui.selectbox if box.label == "Alert language").select("ru")
    next(button for button in ui.button if button.label == "Save Telegram settings").click().run()
    assert not ui.exception
    saved = Workspace("local", path).get("settings", "telegram-alerts")
    assert saved["automatic"] is True and saved["locale"] == "ru"
    with patch("src.integration_views.deliver", return_value=[{"status": "Sent"}]) as deliver_test:
        next(box for box in ui.checkbox if box.label == "I authorize a message to the configured recipients").check().run()
        next(button for button in ui.button if button.label == "Send test notification").click().run()
        assert not ui.exception
        assert deliver_test.call_args.kwargs == {"test": True, "locale": "ru"}


def test_storage_uses_private_object_read_endpoint(monkeypatch):
    monkeypatch.setenv("QORGAN_STORAGE_URL", "https://storage.example.test")
    monkeypatch.setenv("QORGAN_STORAGE_BUCKET", "qorgan-evidence")
    monkeypatch.setenv("QORGAN_STORAGE_TOKEN", "test-token")
    with patch("src.evidence.build_opener") as factory:
        open_request = factory.return_value.open
        open_request.return_value.__enter__.return_value.read.return_value = b"image"
        key = save_evidence(b"image", "image/png", ".png")
        assert read_evidence(key, 10) == b"image"
        upload, download = [call.args[0] for call in open_request.call_args_list]
        assert upload.full_url.endswith(f"/object/qorgan-evidence/{key}")
        assert download.full_url.endswith(f"/object/authenticated/qorgan-evidence/{key}")
        assert download.get_header("Authorization") == "Bearer test-token"


def test_live_events_cooldown_continuity_and_reopen(tmp_path):
    from src.live_events import record_observations
    path = tmp_path / "events.db"
    staff = Workspace("local", path)
    report = {"created_at": "2026-12-05T00:00:00Z", "summary": {"violations": 1}}
    for now in [0, 5, 100]:
        record_observations(staff, "same camera", report, None, 30, now=now)
    assert len(staff.records("live-event")) == 1
    clear = {**report, "summary": {"violations": 0}}
    record_observations(staff, "same camera", clear, None, 30, now=101)
    record_observations(Workspace("local", path), "same camera", report, None, 30, now=102)
    assert len(staff.records("live-event")) == 2
    assert Workspace("anonymous", path).records("live-event") == []


def test_ui_catalog_covers_static_labels_in_all_languages():
    import ast
    from html.parser import HTMLParser
    from scripts.fetch_model import ROOT
    from src.i18n import phrases
    keys = set()
    for file in [ROOT / "app.py", ROOT / "src/demo_view.py", *(ROOT / "src").glob("*views.py")]:
        for call in ast.walk(ast.parse(file.read_text())):
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "t"
                    and call.args and isinstance(call.args[0], ast.Constant)):
                keys.add(call.args[0].value)

    class Labels(HTMLParser):
        def handle_starttag(self, tag, attrs):
            keys.update(value for name, value in attrs if name in {"data-t", "data-alt"})

    Labels().feed((ROOT / "services/live_assets/index.html").read_text())
    for locale in ("kk", "ru", "en"):
        catalogue = phrases(locale)
        assert not keys - catalogue.keys()
        assert all(catalogue[key].strip() for key in keys)


@pytest.mark.parametrize("locale", ("kk", "ru", "en"))
def test_live_demo_renders_without_a_service(locale):
    from streamlit.testing.v1 import AppTest
    from src.i18n import translate

    ui = AppTest.from_string("""
from src.demo_view import live_demo_page
live_demo_page(None)
""", default_timeout=15)
    ui.session_state["locale"] = locale
    ui.run()
    assert not ui.exception
    assert any(translate("Live Demo", locale) in block.body for block in ui.get("html"))
    assert ui.text_area[0].label == translate("Editable demo polygon preset", locale)


def test_key_rotation_clears_all_private_widget_state(monkeypatch, tmp_path):
    import hashlib
    from streamlit.testing.v1 import AppTest
    from scripts.fetch_model import ROOT
    monkeypatch.setenv("QORGAN_ADMIN_KEY", "new-operator-key")
    monkeypatch.setenv("SITEGUARD_DB", str(tmp_path / "demo.db"))
    ui = AppTest.from_file(str(ROOT / "app.py"))
    ui.session_state["admin_authorized"] = hashlib.sha256(b"old-operator-key").hexdigest()
    ui.session_state["private_form_draft"] = "sensitive"
    ui.run()
    assert not ui.exception
    assert "admin_authorized" not in ui.session_state
    assert "private_form_draft" not in ui.session_state
    assert ui.session_state["history_scope"] != "local"
