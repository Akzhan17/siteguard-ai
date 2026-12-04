# Qorgan-AI recovery status

## Baseline recovered on 5 December 2026

The working tree started on main at 56c9c0e with 18 modified tracked files, substantial untracked Phase 2 work, and an empty Git index. Keep the working tree intact. No commits, pushes or deployments were made. The previous session had already added the split API and Live services, additive private workspace records, translated screens, catalogue leads, equipment illustrations and a measured CPU evaluation. Release preparation, deeper evaluation outputs and acceptance testing were still open.

The original Python 3.11 suite ran before changes, with 52 passing tests and one Starlette deprecation warning. Dependency check and Live JavaScript syntax check passed. Inspected README, implementation plan, deployment runbooks, API reference, environment example, source, tests and existing changes. The ignored runtime contains older verification copies and demo SQLite data. A complete 618 MiB archive, extracted validation split and previous evaluation log were recovered under /private/tmp. The pinned checkpoint was already present.

## Feature inventory

| Area | Status | Evidence and files | Remaining work, dependencies and deployment readiness |
| --- | --- | --- | --- |
| A · Branding | COMPLETED AND TESTED | Streamlit view tests and both entrypoints use Qorgan-AI and Qorgan-AI Live. | Preserve existing internal identifiers. |
| B · Localization | PARTIALLY IMPLEMENTED | src/i18n, Streamlit views and Live share the catalog. Static-label coverage test passes. | Review data-driven labels, charts, history and errors in all three languages. |
| C · Private persistence | BLOCKED BY EXTERNAL CONFIGURATION | src/platform_store.py, src/database.py, src/evidence.py and deploy/supabase.sql provide scoped records and private evidence. SQLite isolation tests pass. | Verify PostgreSQL locally, then verify hosted role, pooler, private bucket and persistence across redeployment with approved credentials. |
| D · Evaluation | PARTIALLY IMPLEMENTED | scripts/evaluate.py, docs/EVALUATION.md and the recovered JSON and CPU log cover 200 labeled validation images. | Verify archive, add per-class metrics, charts, inference timing and overlap disclosure, and display saved artifacts. |
| E · Map | PARTIALLY IMPLEMENTED | src/catalogue.py and src/platform_views.py expose seven leads, filters, registration and one street reference. Catalogue and GeoJSON tests pass. | Recheck source dates, statuses, contractors, and approximate or exact locations. |
| F · Equipment | COMPLETED AND TESTED | src/equipment.py, src/workflows.py, src/platform_views.py and assets/equipment. Tests exercise separate illustrative readings and manual thresholds. | Real sensor ingestion and field validation remain future work. |
| G · Image inspection | COMPLETED AND TESTED | Real model, association, annotation, history and zone tests passed under Python 3.11. | Run hosted smoke tests after approval. |
| G · Video and evidence | PARTIALLY IMPLEMENTED | API submission, queue, reports, zone events and video output are exercised in tests. | Improve progress and project binding. Verify configured H.264 output and hosted persistence. In-flight jobs are process-local. |
| H · Risk register | PARTIALLY IMPLEMENTED | src/risks.py, src/workflows.py and src/platform_views.py preserve legacy scoring and test new review transitions. | Verify site/source consistency and connect saved Live events directly to review workflow. |
| I · Live | PARTIALLY IMPLEMENTED | services/live.py and live_assets include automatic sampling, replay, counters, stop and proposal logic. API and debounce tests passed. | Run in-process browser replay/camera smoke tests and verify a hosted device. |
| J · Telegram | BLOCKED BY EXTERNAL CONFIGURATION | src/notifications.py tests verify mocked eligibility and repeat suppression. | Confirm recipients and explicit permission before real sends. Verify cooldown concurrency. |
| K · Security and privacy | PARTIALLY IMPLEMENTED | Baseline tests cover authorization, job ownership, evidence keys, key rotation and anonymous scopes. | Review resource limits, cross-workspace consistency and public/private data boundaries. |
| Cloud release | BLOCKED BY EXTERNAL CONFIGURATION | Existing Dockerfiles and docs/CLOUD.md outline three independently hosted processes. | Verify current plan limits. Obtain push and deploy approval, provision services and run HTTPS acceptance. |
| 3D, continuous IP cameras, advanced maintenance | NOT STARTED | Deferred roadmap. | No dependency for the competition prototype. |

## Recovery continuation

- **Evaluation · COMPLETED AND TESTED.** Verified the recovered archive and checkpoint digests. Reran the 200-image CPU validation, reproduced the aggregate result, and verified that each matrix truth column totals the saved label count. The dashboard and evaluation page read the static assets. Training-data independence remains unestablished. See [the measured run](EVALUATION.md).
- **Persistence · BLOCKED BY EXTERNAL CONFIGURATION.** The restricted `qorgan_app` role passed a disposable PostgreSQL smoke test with reopened connections and API and Live reads. Supabase credentials, network access, verified TLS, bucket permissions and cloud persistence acceptance remain external.
- **Map · PARTIALLY IMPLEMENTED.** All seven leads show dated source reports and current status remains unknown. Local filters distinguish location evidence. The two source-linked public reference pins mark the Titov neighbourhood and Zhankozha Batyr Street. No parcel-level coordinates were recovered. Three named contractors are sourced. The rail project's official project archive was unavailable and the 2023 hearing venue is excluded as a site pin. [Medical projects](https://www.gov.kz/org/kyzylorda/press/news/details/1325853?lang=ru) · [Road works](https://www.gov.kz/org/kyzylorda/press/news/details/1304512) · [Pedestrian bridge](https://www.gov.kz/org/kyzylorda/press/news/details/1281980?lang=ru) · [Rail hearing](https://www.gov.kz/org/kyzylorda-tabigat/press/article/details/119945?lang=ru)
- **Security and workflows · PARTIALLY IMPLEMENTED.** Registered-project validation now runs inside the API token's workspace. Public leads are unavailable in operational selectors. Camera events can be attached to proposed risks. A linked risk inherits the evidence site. Modern zone observations show pending review. The database keeps legacy statuses and scores. Uploads have a time limit and a single concurrent video receiver. Deploy real-data Streamlit behind hosting-level identity, including its media and download routes.
- **Equipment · COMPLETED AND TESTED.** Retained the three credited category images. Equipment limits and intervals can be edited for later assessments. Existing assessments retain their recorded threshold snapshot. Readings entered in the management form are manual. Demo readings are simulated. Sensor ingestion has no configured source.
- **Live and video · COMPLETED AND TESTED in process.** The original slideshow remains available and the separate CC0 live-action H.264 clip is bundled for replay. Added registered-site selection, camera proposal refresh, translated timeline entries, automatic video job progress polling and serial browser frame requests across feed changes. Hosted camera permissions, cold starts and real cloud capacity are still acceptance checks.
- **Cloud release · BLOCKED BY EXTERNAL CONFIGURATION.** Review [the checklist](CLOUD_DEPLOYMENT_CHECKLIST.md) and [Render configuration](../render.yaml). Wait for owner approval before publishing or deploying. No hosted PostgreSQL, storage or Telegram delivery was attempted.

## Verification at handoff

| Check | Result |
| --- | --- |
| Python 3.11 test suite | 57 passed with FFmpeg configured. One upstream Starlette deprecation warning. Tests cover real CPU photo and sampled video inference, completed video and evidence after API restart, scoped project and job access, incident confirmation, saved evaluation rendering in all three locales, and mocked Telegram and Supabase requests. |
| PostgreSQL | Disposable local instance passed with the application schema and restricted role, on a Unix socket. Connection reopening and service restart kept scoped records available. |
| Browser | Headless Chrome loaded the live-action clip and slideshow and exercised a simulated camera through intercepted HTTPS routes. Stop halted sampling and released the track. First frame round trip 2.095 s, subsequent sampled calls 0.135–0.296 s in that run. Hosted performance will vary. |
| Dataset | Reused the verified original archive and extracted validation split. Actual CPU validation of 200 images and 1,115 boxes produced the saved metrics and plots. |
| Build and release checks | Python compilation, JavaScript syntax, pip dependency consistency, YAML parsing, Git diff whitespace and ignore checks passed. Docker image builds and provider deployment still need the release environment. |
| External integration | Hosted database, private Supabase bucket, actual camera hardware on its HTTPS origin and Telegram recipients await configuration and acceptance. No push, deployment or outbound Telegram send occurred. |

## Files changed during this recovery

- Added `docs/RECOVERY_STATUS.md`, `docs/CLOUD_DEPLOYMENT_CHECKLIST.md`, `render.yaml`, `assets/construction-replay.mp4`, and the four evaluation artifacts in `assets/evaluation/`.
- Updated management and persistence in `app.py`, `src/database.py`, `src/catalogue.py`, `src/views.py`, `src/operations_views.py`, `src/platform_views.py`, `src/integration_views.py`, `src/workflows.py`, `src/live_events.py`, `src/notifications.py`, `src/service_client.py` and `src/i18n/strings.txt`.
- Updated processing and Live in `services/api.py`, `services/live.py`, `services/uploads.py`, `services/video.py`, `services/live_assets/index.html`, `services/live_assets/main.js` and `deploy/live.Dockerfile`.
- Updated `scripts/evaluate.py`, `.gitignore`, `.dockerignore`, `README.md`, `docs/API.md`, `docs/CLOUD.md`, `docs/DEPLOYMENT.md`, `docs/EVALUATION.md`, `docs/IMPLEMENTATION_PLAN.md` and `assets/sample_images/CREDITS.md`.
- Extended `tests/test_operations.py`, `tests/test_phase2.py`, `tests/test_services.py`, `tests/postgres_smoke.py` and `tests/live_replay_smoke.py`.

Git still contains the original unstaged and untracked work plus this recovery. Review the complete tree before staging it. The model, full dataset, raw footage download, databases, secrets, runtime logs, and private artifacts are excluded from the release.
