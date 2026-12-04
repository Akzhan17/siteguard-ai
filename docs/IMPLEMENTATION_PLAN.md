# Qorgan-AI implementation plan

## Audit

The existing Streamlit entrypoint uses callable pages and stable routes for AI Inspection, Danger Zones, Equipment Health, Daily Risk Assessment, Safety Reports, Inspection History, and About. The database layer uses scoped SQLite tables for inspections (JSON with detections), risk issues (the original three-factor score), and danger-zone incidents. The current image and overlays are session-only. Stored reports contain filenames and metadata, while uploaded photos are held in memory. The chart and register views already query SQLite. Equipment telemetry is explicitly simulated.

The existing YOLOv8s loader verifies the pinned BuildVision Hazards v0.3 checkpoint, caches the model, and supports CPU or available GPU inference. Inspection tests cover real CPU inference, association, validation, reporting, SQLite isolation, geometry, and Streamlit views. Deployment currently targets Python 3.11 on Community Cloud and also has a Docker path. CPU wheels, OpenCV libraries, and the model download must remain compatible.

## Problems and proposed changes

- Shared operations require authenticated access and durable storage. Keep anonymous sessions isolated and retain SQLite for demos and development.
- Add versioned, non-destructive schema changes. Retain original JSON reports and the legacy risk register. Use stable project IDs and centrally reviewed risk proposals. Add optional PostgreSQL and private object storage separately from demo operation.
- Introduce a source-attributed public catalogue and map. A source can establish that a project was reported without establishing current status or precise coordinates.
- Keep image inference on the existing code path by default. Add an authenticated FastAPI service and a bounded video queue. Add a separate operator UI that communicates with the service rather than processing camera footage in Streamlit reruns.
- Translate the UI centrally, keeping stored keys and source data stable across languages.
- Provide manual equipment assessment and review history. Keep demonstration readings explicitly labeled.
- Configure alert delivery explicitly and require human review before a detection can trigger a notification.

## Phases and verification

1. Audit and baseline tests.
2. Visible branding, locale selection, access boundaries, and additive persistence.
3. Public catalogue, project management, and filtered analytics.
4. AI service, video jobs, private evidence references, and separate operator UI.
5. Review workflows, equipment assessments, dataset registration, and alerts.
6. Regression tests, deployment runbook, and explicit integration limits.

Hosted PostgreSQL, private buckets, cameras, and Telegram credentials must be supplied by their operator. Validate them separately from the in-process suite. Existing route paths, model weights, filenames, environment settings, and historical records remain compatible.

## Phase 2 verification

Code review covered Streamlit session boundaries, credential rotation, optional multi-workspace API tokens, cached and persisted job lookup, evidence object keys, outbound redirects, upload bounds and PostgreSQL scope filters. The shared operator group intentionally has workspace-wide access. Control individual membership at an identity gateway. Browser session state is discarded on lock or credential rotation. Public equipment forms cannot provision private evidence objects.

The release runbook, dataset evaluation and machine-readable result are in CLOUD.md and EVALUATION.md. Live uses one capture request at a time and releases the camera on stop. The public map retains seven source-linked project records. The rail-overpass record also links a street-level reference point. A government environmental hearing notice identifies the relevant street but the meeting address is not the crossing. The other records retain their source descriptions. None has a parcel-level verified pin or independently established current construction status.

[Overpass hearing notice](https://www.gov.kz/org/kyzylorda-tabigat/press/article/details/119945?lang=ru) · [Street reference](https://yandex.kz/maps/ru/21050/kyzylorda/geo/zhanqozha_batyr_koshesi/1531948965/)

## Recovery continuation

The 5 December recovery is recorded in [Recovery status](RECOVERY_STATUS.md). It supersedes the Phase 2 map and replay notes above. Use the [cloud deployment checklist](CLOUD_DEPLOYMENT_CHECKLIST.md) for release preparation.
