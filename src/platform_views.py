"""Management views for projects, risk review and equipment records."""
import json
import os
from datetime import date, datetime
from html import escape
from hmac import compare_digest

import plotly.graph_objects as go
import streamlit as st

from src.catalogue import CITY_CENTER, demo_projects, public_projects, validate_geometry
from src.images import decode_image
from src.evidence import read_evidence, save_evidence
from src.i18n import t
from src.views import _header, _metrics, _plot
from src.observations import RISK_COLORS, RISK_LEVELS, display_level, risk_rules
from src.reports import LOCAL_ZONE, local_date
from src.workflows import (
    CATEGORIES, DEFECTS, PROJECT_STATUSES, READINGS,
    equipment_assessment, https_url, project_data, propose_risk, review_risk, validate_equipment_thresholds,
)


def project_choices(store):
    locale = st.session_state.get("locale", "en")
    private = store.records("project") if hasattr(store, "records") else []
    return {row["id"]: row for row in [*private, *public_projects(locale)]}


def choose_project(store, key):
    choices = {row["id"]: row for row in store.records("project")} if hasattr(store, "records") else {}
    return st.selectbox(t("Project"), [None, *choices], key=key,
                        format_func=lambda value: choices[value]["name"] if value else t("Unassigned"))


def construction_map(store, admin):
    _header(t("Project"), t("Kyzylorda Construction Map"),
            t("Public sources and separately managed workspace sites."))
    records = project_choices(store)
    records.update({row["id"]: row for row in demo_projects()})
    active_levels = {}
    if hasattr(store, "records"):
        for risk in store.records("risk"):
            if risk["status"] not in ("Resolved", "Rejected") and risk.get("project_id"):
                active_levels.setdefault(risk["project_id"], set()).add(display_level(risk["level"]))

    def risk_level(row):
        return row.get("demo_risk") or next(
            (level for level in RISK_LEVELS if level in active_levels.get(row["id"], ())), None
        )

    left, middle, right = st.columns(3)
    categories = left.multiselect(t("Category"), CATEGORIES, format_func=t)
    statuses = middle.multiselect(t("Status"), PROJECT_STATUSES, format_func=t)
    layer = right.selectbox(t("Map layer"), ("Street", "Satellite"), format_func=t)
    search = st.text_input(t("Search by project name")).casefold().strip()
    show_demo = st.checkbox(t("Show fictional Demo sites"), value=True)

    def location_evidence(row):
        if row.get("demo_risk"):
            return "Fictional demo location"
        if row.get("coordinate_source") and row["verification_status"] == "Verified" and (
            row["coordinates"] or row.get("geometry")
        ):
            return "Verified exact location"
        return "Approximate location" if row.get("reference_point") else "Unverified location"

    visible = [row for row in records.values() if search in t(row["name"]).casefold()
               and (not categories or row["category"] in categories)
               and (not statuses or row.get("reported_status", row["status"]) in statuses)
               and (show_demo or not row.get("demo_risk"))]
    _metrics([(t("Construction sites"), len(visible), "", "navy"), *[
        (t(level), sum(risk_level(row) == level for row in visible), "", tone)
        for level, tone in zip(RISK_LEVELS, ("red", "orange", "green"))
    ]])
    chart = go.Figure()
    for row in visible:
        level = risk_level(row)
        color = RISK_COLORS.get(level, "#73bde8")
        point = row.get("reference_point")
        if row.get("demo_risk") or location_evidence(row) == "Verified exact location":
            point = row.get("coordinates")
        if point:
            status = t(row.get("reported_status", row["status"]))
            spot = t(location_evidence(row))
            risk = t(level) if level else t("Risk not assessed")
            chart.add_trace(go.Scattermap(
                lat=[point[0]], lon=[point[1]], mode="markers", showlegend=False,
                text=[f"<b>{escape(t(row['name']))}</b><br>{escape(t(row['category']))} · {escape(status)}<br>"
                      f"{escape(spot)} · {escape(risk)}"],
                hovertemplate="%{text}<extra></extra>",
                marker={"size": 17, "color": color},
            ))
        geometry = row.get("geometry")
        if not geometry or location_evidence(row) != "Verified exact location":
            continue
        lines = geometry["coordinates"] if geometry["type"] == "Polygon" else [geometry["coordinates"]]
        for line in lines:
            longitude, latitude = zip(*line)
            chart.add_trace(go.Scattermap(lat=latitude, lon=longitude, mode="lines",
                                          name=t(row["name"]), line={"width": 3, "color": color}, showlegend=False))
    chart.update_layout(map={"style": "satellite-streets" if layer == "Satellite" else "carto-voyager",
                             "center": CITY_CENTER, "zoom": 11},
                        height=490, margin={"l": 0, "r": 0, "t": 0, "b": 0},
                        paper_bgcolor="#202327", hoverlabel={"bgcolor": "#202327", "font_color": "#fff"})
    st.plotly_chart(chart, theme=None, config={"scrollZoom": True, "displaylogo": False}, key="construction-city-map")
    if show_demo:
        st.caption(t("Demo sites, their statuses and their risk levels are fictional."))
    if not any(location_evidence(row) == "Verified exact location" for row in visible):
        st.caption(t("No verified project coordinates match the filters."))
    for offset in range(0, len(visible), 3):
        for column, site in zip(st.columns(3), visible[offset:offset + 3]):
            with column.container(border=True):
                st.markdown("**" + t(site["name"]) + "**")
                st.caption(f"{t(site['category'])} · {t(site.get('reported_status', site['status']))}")
                st.caption(f"{t(location_evidence(site))} · {t(risk_level(site) or 'Risk not assessed')}")
    if visible:
        by_id = {row["id"]: row for row in visible}
        selected = st.selectbox(t("Project profile"), tuple(by_id), format_func=lambda value: t(by_id[value]["name"]))
        row = by_id[selected]
        st.subheader(t(row["name"]))
        st.write(t(row["description"]))
        if row.get("reference_source"):
            st.link_button(t(row["reference_label"]), row["reference_source"])
        st.write(f"{t(row['category'])} · {t(row['status'])} · {t(location_evidence(row))}")
        if row.get("source_checked"):
            st.caption(f"{t('Reported status')} · {t(row['reported_status'])} · {row['source_published']}")
            st.caption(f"{t('Source checked')} · {row['source_checked']}")
        if row.get("address") or row.get("contractor"):
            st.write(row.get("address") or "", row.get("contractor") or "")
        if row.get("last_verified_at"):
            st.caption(row["last_verified_at"][:10])
        if row["coordinates"] and row["verification_status"] == "Verified":
            st.write(*row["coordinates"])
            st.link_button(t("Coordinate evidence"), row["coordinate_source"])
        if row.get("source_url"):
            st.link_button(t("Official source"), row["source_url"])
        if admin and store and store.get("project", selected):
            _show_private_photo(row.get("image_key"))
            inspections = [record for record in store.list() if record.get("project_id") == selected]
            risks = [record for record in store.records("risk") if record.get("project_id") == selected]
            machinery = [record for record in store.records("equipment") if record.get("project_id") == selected]
            _metrics([
                (t("Completed inspections"), len(inspections), "", "navy"),
                (t("Potential violations"), sum(item["summary"]["violations"] for item in inspections), "", "orange"),
                (t("Open risks"), sum(risk["status"] in ("Open", "In Progress") for risk in risks), "", "red"),
                (t("Equipment"), len(machinery), "", "navy"),
            ])
            latest_assessments = {}
            for assessment in store.records("equipment-assessment"):
                latest_assessments.setdefault(assessment["equipment_id"], assessment)
            if machinery:
                st.dataframe([{
                    t("Equipment"): item["name"],
                    t("Maintenance priority"): t(latest_assessments[item["id"]]["maintenance_priority"])
                    if item["id"] in latest_assessments else "—",
                } for item in machinery], hide_index=True)
    if admin and store:
        _edit_project(store)


def _show_private_photo(key):
    if key and st.checkbox(t("Show private evidence"), key=f"photo-{key}"):
        try:
            from base64 import b64encode
            image = b64encode(read_evidence(key, 16 * 1024 * 1024)).decode("ascii")
            media = "jpeg" if key.endswith(".jpg") else "png"
            st.html(f'<img src="data:image/{media};base64,{image}" alt="" style="max-width:100%;height:auto">')
        except (OSError, ValueError, KeyError):
            st.warning(t("Evidence could not be opened."))


def _edit_project(store):
    with st.expander(t("Register or edit a project")):
        choices = {record["id"]: record for record in store.records("project")}
        selected = st.selectbox(t("Project"), [None, *choices], key="edit-project",
                                format_func=lambda key: choices[key]["name"] if key else t("New project"))
        row = choices.get(selected, {})
        with st.form(f"project-{selected}"):
            name = st.text_input(t("Name"), row.get("name", ""), max_chars=160)
            desc = st.text_area(t("Description"), row.get("description", ""), max_chars=1500)
            category = st.selectbox(t("Category"), CATEGORIES, index=CATEGORIES.index(row.get("category", CATEGORIES[0])),
                                    format_func=t)
            status = st.selectbox(t("Status"), PROJECT_STATUSES,
                                  index=PROJECT_STATUSES.index(row.get("status", PROJECT_STATUSES[0])), format_func=t)
            address = st.text_input(t("Address"), row.get("address", ""))
            contractor = st.text_input(t("Contractor"), row.get("contractor", ""))
            source = st.text_input(t("Official source"), row.get("source_url", ""))
            coordinate_source = st.text_input(t("Coordinate evidence"), row.get("coordinate_source", ""))
            coords = st.text_input(t("Latitude, longitude"), ", ".join(map(str, row.get("coordinates") or [])))
            verified = st.checkbox(t("Verified"), value=row.get("verification_status") == "Verified")
            photo = st.file_uploader(t("Project photo"), type=["jpg", "jpeg", "png"])
            geometry = st.file_uploader(t("GeoJSON boundary or route"), type=["json", "geojson"])
            if st.form_submit_button(t("Save project")):
                try:
                    payload = project_data(name, category, status, description=desc, address=address,
                                           contractor=contractor, source_url=source, coordinate_source=coordinate_source,
                                           coordinates=tuple(map(float, coords.split(","))) if coords.strip() else None,
                                           verified=verified)
                    if geometry:
                        if geometry.size > 125_000 or not https_url(coordinate_source):
                            raise ValueError("Geometry requires a coordinate evidence URL and a small GeoJSON file.")
                        payload["geometry"] = validate_geometry(json.loads(geometry.getvalue()))
                    if photo:
                        import io
                        output = io.BytesIO()
                        decode_image(photo.getvalue()).save(output, "PNG")
                        payload["image_key"] = save_evidence(output.getvalue(), "image/png", ".png")
                        if not payload["image_key"]:
                            raise ValueError("Configure private storage before uploading evidence.")
                    if selected:
                        store.revise("project", row, payload)
                    else:
                        store.add("project", payload)
                    st.rerun()
                except (ValueError, OSError, KeyError):
                    st.error(t("Check the input and configured storage, then retry."))


def review_register(store, *, admin=False):
    st.subheader(t("Central risk register"))
    if not hasattr(store, "records"):
        return []
    with st.expander(t("Add Risk")):
        with st.form("central-risk", clear_on_submit=True):
            project_id = choose_project(store, "central-project")
            hazard = st.text_input(t("Hazard"), max_chars=160)
            description = st.text_area(t("Description"), max_chars=1500)
            level = st.selectbox(t("Risk level"), tuple(reversed(RISK_LEVELS)), format_func=t)
            if st.form_submit_button(t("Add Risk")):
                try:
                    record = propose_risk("Manual", hazard, description, 1, 1, project_id=project_id)
                    store.add("risk", {**record, "level": level, "score": None})
                    st.success(t("Risk submitted for review."))
                except ValueError as error:
                    st.error(t(str(error)))
    with st.expander(t("Automatic risk classification")):
        rules = risk_rules(store)
        with st.form("observation-rules"):
            updated = {kind: st.selectbox(t(kind), RISK_LEVELS, index=RISK_LEVELS.index(level), format_func=t)
                       for kind, level in rules.items()}
            if st.form_submit_button(t("Save risk rules")):
                existing = store.get("settings", "observation-rules")
                if existing:
                    store.revise("settings", existing, {"rules": updated})
                else:
                    store.add("settings", {"rules": updated}, identifier="observation-rules")
                st.rerun()

    records = store.records("risk")
    risks = [{**record, "level": display_level(record["level"])} for record in records]
    risks.extend({
        "id": f"legacy:{issue.id}", "legacy_id": issue.id, "source": "Manual",
        "hazard": issue.category, "description": issue.description, "level": display_level(issue.priority),
        "score": issue.score, "legacy_status": issue.status,
        "status": "Resolved" if issue.status == "Closed" else "Open", "deadline": issue.due_date.isoformat(),
        "project_id": None, "created_at": None, "evidence": None,
    } for issue in store.risks())
    projects = project_choices(store)
    cols = st.columns(2)
    filter_levels = cols[0].multiselect(t("Risk level"), RISK_LEVELS, format_func=t)
    filter_source = cols[1].selectbox(t("Source"), (None, "AI-generated", "Manual"),
                                     format_func=lambda entry: t(entry or "All sources"))
    interval = cols[0].date_input(t("Date range"), value=(), key="risk-window")
    filter_project = cols[1].selectbox(t("Project"), [None, *projects], key="risk-project-filter",
                                      format_func=lambda key: projects[key]["name"] if key else t("All projects"))

    def included(row):
        timestamp = row.get("observed_at") or row.get("created_at")
        day = datetime.fromisoformat(timestamp).astimezone(LOCAL_ZONE).date() if timestamp else None
        automated = row["source"] in ("AI Inspection", "Danger Zones", "Live Demo", "Qorgan-AI Live")
        return ((not filter_levels or row["level"] in filter_levels)
                and (not filter_source or automated == (filter_source == "AI-generated"))
                and (not filter_project or row.get("project_id") == filter_project)
                and (not interval or day and interval[0] <= day <= interval[-1]))

    filtered = [row for row in risks if included(row)]
    _metrics([(t(level), sum(row["level"] == level for row in filtered), "", tone)
              for level, tone in zip(RISK_LEVELS, ("red", "orange", "green"))])
    if not filtered:
        st.caption(t("No risk proposals yet."))
        return filtered
    st.dataframe([{
        t("Risk level"): t(row["level"]), t("Source"): t(row["source"]),
        t("Timestamp"): local_date(stamp) if (stamp := row.get("observed_at") or row.get("created_at")) else "—",
        t("Project"): projects.get(row["project_id"], {}).get("name") or t("Unassigned"),
        t("Evidence"): row.get("filename") or row["evidence"] or "—",
        t("Description"): t(row["description"]),
        t("Review status"): t("Confirmed" if row.get("human_verified") else "Rejected"
                              if row["status"] == "Rejected" else "Historical" if row.get("legacy_id") else "Pending Review"),
        t("Resolution status"): t(row["status"] if row["status"] != "Pending Review" else "Unresolved"),
    } for row in filtered], hide_index=True)
    choices = {row["id"]: row for row in filtered}
    selected = st.selectbox(t("Risk issue"), tuple(choices),
                            format_func=lambda key: f"{t(choices[key]['hazard'])} · {t(choices[key]['level'])} · {key[:8]}")
    record = choices[selected]
    st.write(t(record["description"]))
    if record.get("filename"):
        st.caption(f"{t('Evidence')} · {record['filename']}" + (
            f" · {record['timestamp_seconds']:.1f} s" if record.get("timestamp_seconds") is not None else ""
        ))
    if admin and record.get("evidence_key") and record["evidence_key"].endswith((".png", ".jpg")):
        _show_private_photo(record["evidence_key"])
    if record.get("legacy_id"):
        st.caption(t("Historical score") + f" · {record['score']}/125")
        with st.form(f"legacy-review-{selected}"):
            from src.risks import STATUSES
            status = st.selectbox(t("New status"), STATUSES, index=STATUSES.index(record["legacy_status"]), format_func=t)
            if st.form_submit_button(t("Save review")):
                store.set_risk_status(record["legacy_id"], status)
                st.rerun()
        return filtered
    allowed = {
        "Pending Review": ("Open", "Rejected"), "Open": ("In Progress", "Resolved"),
        "In Progress": ("Resolved",), "Resolved": (), "Rejected": (),
    }[record["status"]]
    if allowed:
        with st.form(f"review-risk-{selected}"):
            status = st.selectbox(t("New status"), allowed, format_func=t)
            reviewer = st.text_input(t("Reviewer"), max_chars=120)
            person = st.text_input(t("Responsible person"), record["responsible_person"], max_chars=120)
            action = st.text_area(t("Corrective action"), record["corrective_action"], max_chars=1000)
            deadline = st.date_input(t("Deadline"), date.fromisoformat(record["deadline"]) if record["deadline"] else date.today())
            if st.form_submit_button(t("Save review")):
                try:
                    result = review_risk(record, status, reviewer, responsible=person, action=action, deadline=deadline)
                    original = store.get("risk", selected)
                    store.revise("risk", original, result)
                    st.rerun()
                except ValueError as error:
                    st.error(t(str(error)))
    return filtered


def equipment_register(store, admin=False):
    if not hasattr(store, "records"):
        return
    with st.expander(t("Register equipment")):
        with st.form("equipment-register", clear_on_submit=True):
            name = st.text_input(t("Name"), max_chars=160)
            identifier = st.text_input(t("Equipment ID"), max_chars=100)
            kind = st.selectbox(t("Category"), ("Crane", "Bulldozer", "Excavator", "Other"), format_func=t)
            project = choose_project(store, "equipment-project")
            limits = st.text_area(t("Equipment-specific thresholds (JSON)"), "{}")
            interval = st.number_input(t("Service interval in hours"), min_value=0)
            days = st.number_input(t("Service interval in days"), min_value=0)
            photo = st.file_uploader(t("Equipment photo"), type=["jpg", "jpeg", "png"]) if admin else None
            if st.form_submit_button(t("Register equipment")):
                try:
                    thresholds = validate_equipment_thresholds(json.loads(limits))
                    if not name.strip() or not identifier.strip():
                        raise ValueError
                    payload = dict(name=name.strip(), identifier=identifier.strip(), type=kind, project_id=project,
                                   thresholds=thresholds, service_interval_hours=interval, service_interval_days=days)
                    if photo:
                        import io
                        output = io.BytesIO()
                        decode_image(photo.getvalue()).save(output, "PNG")
                        payload["image_key"] = save_evidence(output.getvalue(), "image/png", ".png")
                        if not payload["image_key"]:
                            raise ValueError
                    store.add("equipment", payload)
                    st.success(t("Equipment registered."))
                except (ValueError, TypeError, OSError, KeyError):
                    st.error(t("Enter valid equipment details and ranges."))
    assets = {asset["id"]: asset for asset in store.records("equipment")}
    if not assets:
        return
    selected = st.selectbox(t("Equipment"), tuple(assets), format_func=lambda key: f"{assets[key]['name']} · {assets[key]['identifier']}")
    asset = assets[selected]
    if admin:
        _show_private_photo(asset.get("image_key"))
    with st.expander(t("Equipment settings")):
        with st.form(f"equipment-settings-{selected}"):
            limits = st.text_area(t("Equipment-specific thresholds (JSON)"),
                                  json.dumps(asset.get("thresholds", {}), ensure_ascii=False, indent=2))
            interval = st.number_input(t("Service interval in hours"), min_value=0,
                                       value=int(asset.get("service_interval_hours") or 0))
            days = st.number_input(t("Service interval in days"), min_value=0,
                                   value=int(asset.get("service_interval_days") or 0))
            if st.form_submit_button(t("Save equipment settings")):
                try:
                    thresholds = validate_equipment_thresholds(json.loads(limits))
                    store.revise("equipment", asset, {"thresholds": thresholds,
                                                      "service_interval_hours": interval, "service_interval_days": days})
                    st.rerun()
                except json.JSONDecodeError:
                    st.error(t("Enter valid equipment details and ranges."))
                except ValueError as error:
                    st.error(t(str(error)))
    assessments = [row for row in store.records("equipment-assessment") if row["equipment_id"] == selected]
    maintenance = [row for row in store.records("maintenance") if row["equipment_id"] == selected]
    if assessments:
        latest = assessments[0]
        tone = {"Low": "green", "Medium": "orange", "High": "red"}.get(latest["maintenance_priority"], "orange")
        _metrics([(t("Health score"), latest["health_score"] if latest["health_score"] is not None else "—", t("Manual"), tone),
                  (t("Maintenance priority"), t(latest["maintenance_priority"]), latest["assessment_date"], "orange")])
    st.caption(t("Assistance only. Use equipment-specific guidance and qualified mechanical inspection."))
    with st.expander(t("Assessment history"), expanded=True):
        with st.form(f"equipment-assessment-{selected}"):
            st.markdown("**1 · " + t("Visual defects") + "**")
            defects = st.multiselect(t("Visual defects"), DEFECTS, format_func=t)
            st.markdown("**2 · " + t("Measured parameters") + "**")
            keys = st.multiselect(t("Measured parameters"), READINGS, format_func=t)
            values = {key: st.number_input(t(key), min_value=0.0, value=None, key=f"reading-{key}") for key in READINGS}
            notes = st.text_area(t("Description"))
            st.markdown("**3 · " + t("Human reviewed") + "**")
            reviewed = st.checkbox(t("Human reviewed"))
            photo = st.file_uploader(t("Evidence"), type=["jpg", "jpeg", "png"]) if admin else None
            if st.form_submit_button(t("Save assessment")):
                try:
                    if any(values[key] is None for key in keys):
                        raise ValueError("Enter a reading for each selected parameter.")
                    assessed = equipment_assessment(asset, defects, {key: values[key] for key in keys},
                                                    assessments, maintenance, notes, reviewed)
                    if photo:
                        import io
                        output = io.BytesIO()
                        decode_image(photo.getvalue()).save(output, "PNG")
                        assessed["evidence_key"] = save_evidence(output.getvalue(), "image/png", ".png")
                        if not assessed["evidence_key"]:
                            raise ValueError("Configure private storage before uploading evidence.")
                    store.add("equipment-assessment", assessed)
                    st.rerun()
                except (ValueError, OSError, KeyError) as error:
                    st.error(t(str(error)) if isinstance(error, ValueError) else t("Evidence could not be saved."))
        if assessments:
            if admin:
                _show_private_photo(assessments[0].get("evidence_key"))
            for recommendation in assessments[0]["recommendations"]:
                st.caption(t(recommendation))
            st.json(assessments[0], expanded=False)
            st.dataframe([{t("Due date"): item["assessment_date"], t("Health score"): item["health_score"],
                           t("Maintenance priority"): t(item["maintenance_priority"])}
                          for item in assessments], hide_index=True)
    with st.expander(t("Maintenance history")):
        with st.form(f"maintenance-{selected}", clear_on_submit=True):
            work = st.text_input(t("Description"), max_chars=500)
            technician = st.text_input(t("Responsible person"), max_chars=160)
            when = st.date_input(t("Service date"), max_value=date.today())
            hours = st.number_input(t("Operating hours"), min_value=0.0)
            if st.form_submit_button(t("Save maintenance record")):
                if work.strip() and technician.strip() and when <= date.today():
                    store.add("maintenance", dict(equipment_id=selected, description=work.strip(),
                                                  performed_by=technician.strip(), service_date=when.isoformat(), hours=hours))
                    st.rerun()
                st.error(t("Enter the maintenance work and technician."))
        if maintenance:
            st.dataframe([{t("Description"): row["description"], t("Responsible person"): row["performed_by"],
                           t("Service date"): row["service_date"], t("Operating hours"): row["hours"]}
                          for row in maintenance], hide_index=True)


def settings_page(store, admin):
    expected = os.getenv("QORGAN_ADMIN_KEY", "")
    if not admin:
        if expected:
            with st.form("unlock-admin"):
                key = st.text_input(t("Access key"), type="password")
                if st.form_submit_button(t("Unlock")):
                    if compare_digest(key.encode(), expected.encode()):
                        import hashlib
                        st.session_state.clear()
                        st.session_state.admin_authorized = hashlib.sha256(expected.encode()).hexdigest()
                        st.rerun()
                    st.error(t("Access denied."))
        else:
            st.caption(t("Administrator access has not been configured."))
        return
    if st.button(t("Lock workspace")):
        st.session_state.clear()
        st.rerun()
