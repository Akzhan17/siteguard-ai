"""Management views for project, review, equipment and evaluation records."""
import json
import os
from datetime import date
from hmac import compare_digest

import plotly.graph_objects as go
import streamlit as st

from src.catalogue import CITY_CENTER, public_projects, validate_geometry
from src.images import decode_image
from src.evidence import read_evidence, save_evidence
from src.i18n import t
from src.views import EVALUATION_ASSETS, METRIC_LABELS, _header, _metrics, _plot
from src.workflows import (
    CATEGORIES, DEFAULT_MATRIX, DEFECTS, PROJECT_STATUSES, READINGS, RISK_SOURCES, RISK_STATES,
    equipment_assessment, https_url, priority, project_data, propose_risk, review_risk, validate_equipment_thresholds,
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
    search = st.text_input(t("Search by project name")).casefold().strip()
    left, right = st.columns(2)
    categories = left.multiselect(t("Category"), CATEGORIES, format_func=t)
    statuses = right.multiselect(t("Status"), PROJECT_STATUSES, format_func=t)
    locations = st.multiselect(t("Location evidence"), ("Verified exact location", "Approximate location", "Unverified location"),
                               format_func=t)
    def location_evidence(row):
        if row.get("coordinate_source") and row["verification_status"] == "Verified" and (
            row["coordinates"] or row.get("geometry")
        ):
            return "Verified exact location"
        return "Approximate location" if row.get("reference_point") else "Unverified location"

    visible = [row for row in records.values() if search in row["name"].casefold()
               and (not categories or row["category"] in categories)
               and (not statuses or row.get("reported_status", row["status"]) in statuses)
               and (not locations or location_evidence(row) in locations)]
    pins = [row for row in visible if row["coordinates"] and row.get("coordinate_source")
            and row["verification_status"] == "Verified"]
    chart = go.Figure(go.Scattermap(
        lat=[row["coordinates"][0] for row in pins], lon=[row["coordinates"][1] for row in pins],
        text=[row["name"] for row in pins], mode="markers", marker={"size": 14, "color": "#5cdfbc"},
        hovertemplate="%{text}<extra></extra>",
    ))
    for row in visible:
        if row.get("reference_point"):
            lat, lon = row["reference_point"]
            chart.add_trace(go.Scattermap(lat=[lat], lon=[lon], mode="markers",
                name=t(row["reference_label"]), text=[row["name"] + " · " + t(row["reference_label"])],
                hovertemplate="%{text}<extra></extra>", marker={"size": 11, "color": "#f1af55"}))
        geometry = row.get("geometry")
        if not geometry or not row.get("coordinate_source") or row["verification_status"] != "Verified":
            continue
        lines = geometry["coordinates"] if geometry["type"] == "Polygon" else [geometry["coordinates"]]
        for line in lines:
            longitude, latitude = zip(*line)
            chart.add_trace(go.Scattermap(lat=latitude, lon=longitude, mode="lines", name=row["name"],
                                          line={"width": 3, "color": "#5cdfbc"}, showlegend=False))
    chart.update_layout(map={"style": "open-street-map", "center": CITY_CENTER, "zoom": 11})
    _plot(chart, height=460)
    if not pins:
        st.caption(t("No verified project coordinates match the filters."))
    if visible:
        by_id = {row["id"]: row for row in visible}
        selected = st.selectbox(t("Project profile"), tuple(by_id), format_func=lambda value: by_id[value]["name"])
        row = by_id[selected]
        st.subheader(row["name"])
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


def review_register(store):
    st.subheader(t("Central risk register"))
    if not hasattr(store, "records"):
        return
    settings = store.get("settings", "risk-matrix") or {}
    matrix = settings.get("thresholds", DEFAULT_MATRIX)
    inspections = {row["inspection_id"]: row for row in store.list()}
    evidence_entries = (
        ("AI Inspection", {report["inspection_id"]: (report["filename"], report.get("project_id"))
                           for report in [*inspections.values(), *store.records("video-inspection")]}),
        ("Danger Zones", {row["id"]: (row["filename"], row.get("project_id") or
                          inspections.get(row["inspection_id"], {}).get("project_id")) for row in store.incidents()}),
        ("Equipment Health", {row["id"]: (row["assessment_date"], row.get("project_id"))
                              for row in store.records("equipment-assessment")}),
        ("Qorgan-AI Live", {row["id"]: (f"{t(row['category'])} · {row['observed_at']}", row.get("project_id"))
                            for row in store.records("live-event")}),
    )
    with st.expander(t("Propose risk"), expanded=True):
        source = st.selectbox(t("Source"), RISK_SOURCES, format_func=t, key="central-source")
        options = dict(evidence_entries).get(source, {})
        evidence_id = st.selectbox(t("Evidence"), [None, *options],
                                   format_func=lambda key: options[key][0] if key else "—") if source != "Manual" else None
        with st.form("central-risk", clear_on_submit=True):
            project_id = choose_project(store, "central-project")
            hazard = st.text_input(t("Hazard"), max_chars=160)
            description = st.text_area(t("Description"), max_chars=1500)
            location = st.text_input(t("Location"), max_chars=160)
            probability = st.number_input(t("Probability"), 1, 5, 3)
            severity = st.number_input(t("Severity"), 1, 5, 3, key="central-severity")
            if st.form_submit_button(t("Propose risk")):
                try:
                    evidence_project = options[evidence_id][1] if evidence_id else None
                    if evidence_project and store.get("project", evidence_project):
                        if project_id and project_id != evidence_project:
                            raise ValueError("The selected project differs from the evidence project.")
                        project_id = evidence_project
                    payload = propose_risk(source, hazard, description, probability, severity, project_id=project_id,
                                           evidence=evidence_id, matrix=matrix, location=location)
                    store.add("risk", payload)
                    st.success(t("Risk submitted for review."))
                except ValueError as error:
                    st.error(t(str(error)))
    risks = {item["id"]: item for item in store.records("risk")}
    if not risks:
        st.caption(t("No risk proposals yet."))
        return
    selected = st.selectbox(t("Risk issue"), tuple(risks),
                            format_func=lambda key: f"{risks[key]['hazard']} · {t(risks[key]['status'])} · {key[:8]}")
    record = risks[selected]
    st.write(record["description"], f"{t(record['level'])} · {record['score']}/25")
    st.dataframe([{t("Status"): t(entry["status"]), t("Reviewer"): entry.get("reviewer") or "—",
                   t("Timestamp"): entry["at"]} for entry in record["history"]], hide_index=True)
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
                    store.revise("risk", record, result)
                    st.rerun()
                except ValueError as error:
                    st.error(t(str(error)))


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


def dataset_page(store, admin):
    _header(t("Records"), t("Dataset & Model Evaluation"), t("Registered statistics and measured evaluation results."))
    from scripts.fetch_model import ROOT
    st.caption("BuildVision Hazards v0.3 · YOLOv8s")
    benchmark = EVALUATION_ASSETS / "metrics.json"
    if not benchmark.is_file():
        benchmark = ROOT / "docs/evaluation-2026-12-05.json"
    if benchmark.is_file():
        with st.expander(t("200-image validation subset"), expanded=True):
            measured = json.loads(benchmark.read_text(encoding="utf-8"))
            st.caption("Ultralytics Construction-PPE · CC BY 4.0")
            st.caption(t("Training-data independence could not be established."))
            rows = [(t("All evaluated classes"), measured["metrics"], sum(measured["classes"].values()))]
            rows.extend((t(name), metrics, measured["classes"][name])
                        for name, metrics in measured.get("per_class", {}).items())
            st.table([{t("Category"): name, t("Annotations"): count,
                       **{t(label): f"{metrics[key]:.1%}" for key, label in METRIC_LABELS.items()}}
                      for name, metrics, count in rows])
            if measured.get("cpu_ms_per_image"):
                st.caption(f"{t('CPU inference per image')}: {measured['cpu_ms_per_image']['inference']:.1f} ms")
                metadata = json.loads((EVALUATION_ASSETS / "evaluation_metadata.json").read_text(encoding="utf-8"))
                matrix = metadata["confusion_matrix"]
                labels = [t(label) for label in matrix["labels"]]
                plot = go.Figure(go.Heatmap(x=labels, y=labels, z=matrix["counts"],
                                            texttemplate="%{z}", colorscale="Blues"))
                plot.update_layout(title=t("Detection confusion matrix"), xaxis_title=t("True label"),
                                   yaxis_title=t("Predicted label"), yaxis_autorange="reversed")
                _plot(plot, height=390)
                chart = go.Figure()
                for key, label in METRIC_LABELS.items():
                    chart.add_bar(name=t(label), x=[t(name) for name in measured["per_class"]],
                                  y=[metrics[key] for metrics in measured["per_class"].values()])
                chart.update_layout(title=t("Performance by class"), barmode="group",
                                    yaxis={"range": [0, 1], "tickformat": ".0%"})
                _plot(chart, height=350)
            st.link_button(t("Source"), measured["source"])
    st.link_button(t("Documentation"), "https://huggingface.co/constructelligence/construction-site-safety-hazards")
    if not admin or not store:
        return
    with st.expander(t("Register dataset")):
        with st.form("register-dataset"):
            name = st.text_input(t("Name"))
            version = st.text_input(t("Dataset version"))
            source = st.text_input(t("Source"))
            details = st.file_uploader(t("Dataset statistics (JSON)"), type=["json"])
            if st.form_submit_button(t("Register dataset")):
                try:
                    stats = json.loads(details.getvalue()) if details and details.size < 250_000 else {}
                    splits = stats["splits"]
                    classes = stats["classes"]
                    counts = [stats["images"], stats["annotations"], *splits.values(), *classes.values()]
                    if (not name.strip() or not version.strip() or not https_url(source)
                            or set(splits) != {"train", "validation", "test"}
                            or any(type(n) is not int or n < 0 for n in counts)
                            or sum(splits.values()) != stats["images"] or sum(classes.values()) != stats["annotations"]):
                        raise ValueError
                    store.add("dataset", dict(name=name.strip(), version=version.strip(), source=source, stats=stats))
                    st.success(t("Dataset registered."))
                except (ValueError, TypeError, KeyError, AttributeError):
                    st.error(t("Enter a valid dataset metadata file."))
    datasets = {row["id"]: row for row in store.records("dataset")}
    if not datasets:
        st.caption(t("No datasets or evaluation results registered."))
        return
    dataset_id = st.selectbox(t("Dataset version"), tuple(datasets),
                              format_func=lambda key: f"{datasets[key]['name']} · {datasets[key]['version']}")
    stats = datasets[dataset_id]["stats"]
    st.json(stats)
    if stats["classes"]:
        _plot(go.Figure(go.Bar(x=list(stats["classes"]), y=list(stats["classes"].values()),
                              marker_color="#59ba9e")))
    with st.expander(t("Register evaluation")):
        with st.form("register-eval"):
            model = st.text_input(t("Model version"))
            split = st.selectbox(t("Dataset split"), ("test", "validation", "train"), format_func=t)
            provenance = st.text_input(t("Source"))
            metrics = st.file_uploader(t("Evaluation results (JSON)"), type=["json"])
            if st.form_submit_button(t("Register evaluation")):
                try:
                    result = json.loads(metrics.getvalue()) if metrics and metrics.size < 250_000 else {}
                    keys = ("precision", "recall", "f1", "map50", "map50_95")
                    if (not model.strip() or not https_url(provenance) or not isinstance(result, dict)
                            or not any(key in result for key in keys)
                            or any(type(result[key]) not in (int, float) or not 0 <= result[key] <= 1
                                   for key in keys if key in result)):
                        raise ValueError
                    store.add("evaluation", dict(dataset_id=dataset_id, model=model.strip(), split=split,
                                                 source=provenance, metrics=result))
                    st.success(t("Evaluation registered."))
                except (ValueError, TypeError):
                    st.error(t("Enter measured metric values and their source."))
    matches = [row for row in store.records("evaluation") if row["dataset_id"] == dataset_id]
    if matches:
        st.dataframe([{t("Model version"): row["model"], t("Dataset split"): t(row["split"]), t("Source"): row["source"],
                       **{key: value for key, value in row["metrics"].items() if isinstance(value, (int, float))}}
                      for row in matches], hide_index=True)
        for row in matches:
            if "confusion_matrix" in row["metrics"]:
                st.json(row["metrics"]["confusion_matrix"], expanded=False)


def settings_page(store, admin):
    _header(t("Workspace"), t("Settings"), t("Language, access and risk classification."))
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
    if not store:
        return
    config = store.get("settings", "risk-matrix")
    with st.form("risk-matrix"):
        thresholds = [st.number_input(t(label), min_value=2, max_value=25, value=value)
                      for label, value in zip(("Medium", "High", "Critical"),
                                              (config or {}).get("thresholds", DEFAULT_MATRIX))]
        if st.form_submit_button(t("Save risk thresholds")):
            try:
                priority(1, 1, thresholds)
                if config:
                    store.revise("settings", config, {"thresholds": thresholds})
                else:
                    store.add("settings", {"thresholds": thresholds}, identifier="risk-matrix")
                st.success(t("Thresholds saved for new proposals."))
            except ValueError as error:
                st.error(t(str(error)))
