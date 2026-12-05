from datetime import date

import pytest

from src.catalogue import public_projects
from src.i18n import translate
from src.notifications import deliver
from src.observations import register_observations
from src.platform_store import Workspace
from src.workflows import equipment_assessment, priority, project_data, propose_risk, review_risk


def test_localization_does_not_rewrite_stored_codes():
    assert translate("Critical", "kk") == "Сындарлы"
    assert translate("Critical", "ru") == "Критический"
    assert translate("Critical", "en") == "Critical"
    assert priority(5, 5) == (25, "Critical")


def test_catalogue_uses_sources_and_withholds_unverified_coordinates():
    rows = public_projects("kk")
    assert len(rows) == 7 and all(row["source_url"].startswith("https://www.gov.kz/") for row in rows)
    assert all(row["coordinates"] is None and row["status"] == "Unknown" for row in rows)
    with pytest.raises(ValueError, match="evidence"):
        project_data("Project", "Healthcare", "Unknown", coordinates=(45, 66))
    with pytest.raises(ValueError, match="outside"):
        project_data("Project", "Healthcare", "Unknown", coordinates=(91, 66),
                     coordinate_source="https://example.test/evidence")


def test_project_links_scopes_and_risk_history(tmp_path):
    path = tmp_path / "workspace.sqlite3"
    staff = Workspace("local", path)
    demo = Workspace("demo", path)
    project = staff.add("project", project_data(
        "Test workspace project", "Roads", "Planned", verified=True, source_url="https://example.test/"
    ))
    assert demo.records("project") == []
    report = {"inspection_id": "test", "created_at": "2026-12-05T00:00:00+00:00", "detections": []}
    staff.link_inspection(report, project["id"], "Photo")
    assert staff.list()[0]["project_id"] == project["id"]
    proposal = staff.add("risk", propose_risk("AI Inspection", "Test potential hazard", "Test only", 5, 4,
                                             project_id=project["id"], evidence="test"))
    assert proposal["status"] == "Pending Review" and not proposal["human_verified"]
    with pytest.raises(ValueError):
        review_risk(proposal, "Resolved", "Test reviewer")
    change = review_risk(proposal, "Open", "Test reviewer", responsible="Test supervisor", action="Verify",
                         deadline=date(2026, 12, 6))
    opened = staff.revise("risk", proposal, change)
    assert opened["human_verified"] and opened["history"][0]["status"] == "Open"
    with pytest.raises(ValueError, match="changed"):
        staff.revise("risk", proposal, change)
    assert Workspace("local", path).records("risk") == [opened]
    assert not demo.records("risk")


def test_manual_equipment_assessment_uses_per_asset_limits_and_history():
    asset = {"id": "test", "thresholds": {"Oil pressure": [3, 5]}, "service_interval_hours": 100}
    prior = [{"defects": ["Cracks"], "outliers": ["Oil pressure"]}]
    maintenance = [{"service_date": "2026-12-01", "hours": 100}]
    result = equipment_assessment(asset, ["Cracks"], {"Oil pressure": 2.5, "Operating hours": 200},
                                  prior, maintenance, "Test only", True)
    assert result["outliers"] == ["Oil pressure"] and result["repeated_defects"] == ["Cracks"]
    assert result["service_due"] and result["maintenance_priority"] == "High"
    assert result["source"] == "Manual"


def test_telegram_rejects_unreviewed_and_deduplicates_reviewed_alerts(monkeypatch, tmp_path):
    monkeypatch.setenv("QORGAN_TELEGRAM_TOKEN", "mock-token")
    monkeypatch.setenv("QORGAN_TELEGRAM_CHAT_IDS", "mock-recipient")
    monkeypatch.setenv("QORGAN_TELEGRAM_COOLDOWN", "60")
    monkeypatch.setenv("QORGAN_WEBSITE_URL", "https://qorgan.example")
    store = Workspace("local", tmp_path / "alerts.sqlite3")
    sends = []
    def mock_send(token, recipient, message):
        sends.append(message)
        return True
    pending = store.add("risk", propose_risk("Manual", "Test danger", "Test only", 5, 5))
    with pytest.raises(ValueError):
        deliver(store, pending, None, send=mock_send)
    opened = store.revise("risk", pending, review_risk(
        pending, "Open", "Reviewer", responsible="Lead", action="Verify", deadline=date(2026, 12, 6)))
    assert deliver(store, opened, "Test site", send=mock_send, now=lambda: 100)[0]["status"] == "Sent"
    assert deliver(store, {**opened, "revision": 3}, "Test site", send=mock_send, now=lambda: 200) == []
    assert len(sends) == 1 and "Qorgan-AI" in sends[0] and "mock-token" not in sends[0]


@pytest.mark.parametrize("locale", ["kk", "ru", "en"])
def test_automatic_telegram_alerts_are_opt_in_localized_and_deduplicated(monkeypatch, tmp_path, locale):
    monkeypatch.setenv("QORGAN_TELEGRAM_TOKEN", "mock-token")
    monkeypatch.setenv("QORGAN_TELEGRAM_CHAT_IDS", "mock-chat-id,mock-chat-id")
    monkeypatch.delenv("QORGAN_WEBSITE_URL", raising=False)
    messages = []

    def send(token, recipient, message):
        assert (token, recipient) == ("mock-token", "mock-chat-id")
        messages.append(message)
        return True

    monkeypatch.setattr("src.notifications.telegram_send", send)
    store = Workspace("local", tmp_path / "workspace.sqlite3")
    project = store.add("project", {"name": "Test project"})
    report = {"inspection_id": "first", "filename": "sample.jpg", "project_id": project["id"],
              "created_at": "2026-12-05T08:30:00Z"}
    helmet = {"type": "Missing helmet", "count": 1}
    register_observations(store, "AI Inspection", report, [helmet], notify=True)
    assert messages == []
    store.add("settings", {"automatic": True, "locale": locale}, identifier="telegram-alerts")
    register_observations(store, "AI Inspection", report, [helmet], notify=True)
    register_observations(store, "AI Inspection", {**report, "inspection_id": "public"}, [helmet])
    assert messages == []
    assert deliver(store, {}, None, test=True, locale=locale)[0]["status"] == "Sent"
    assert translate("Test notification", locale) in messages.pop()

    for source, hazard, offset in (("AI Inspection", "Missing helmet", None),
                                   ("Danger Zones", "Danger zone occupancy", None),
                                   ("Live Demo", "Missing helmet", 2.0)):
        new_report = {**report, "inspection_id": source}
        event = {"type": hazard, "count": 1, "timestamp_seconds": offset}
        register_observations(store, source, new_report, [event], notify=True)
        register_observations(store, source, new_report, [event], notify=True)
        assert f"{translate('Description', locale)}: {translate(hazard, locale)}" in messages[-1]
        assert f"{translate('Source', locale)}: {translate(source, locale)}" in messages[-1]
        assert f"{translate('Review status', locale)}: {translate('Pending Review', locale)}" in messages[-1]
        assert f"{translate('Project', locale)}: Test project" in messages[-1]
        assert report["created_at"] in messages[-1]
    register_observations(store, "Live Demo", report, [{"type": "Missing safety vest", "count": 1}], notify=True)
    assert len(messages) == 3
    assert "DEMO" not in messages[0] and "DEMO" not in messages[1]
    assert "DEMO" in messages[2] and "+2.0 s" in messages[2]
    history = store.records("notification")
    assert len(history) == 4 and all(row["status"] == "Sent" for row in history)
    assert "mock-chat-id" not in repr(history) and "mock-token" not in repr(history)


def test_geojson_requires_longitude_latitude_and_closed_rings():
    from src.catalogue import validate_geometry
    line = {"type": "LineString", "coordinates": [[65.50, 44.84], [65.51, 44.85]]}
    assert validate_geometry({"type": "Feature", "geometry": line}) == line
    with pytest.raises(ValueError, match="Close"):
        validate_geometry({"type": "Polygon", "coordinates": [[[65, 45], [66, 45], [66, 46], [65, 46]]]})
    with pytest.raises(ValueError):
        validate_geometry({"type": "LineString", "coordinates": [[65, 45], [66, 145]]})
