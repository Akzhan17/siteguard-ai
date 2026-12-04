# Qorgan-AI pre-deployment release review

## Git and safety

Verified 5 December 2026. Local `main`, its tracking ref `origin/main`, and the current GitHub `main` all point to `56c9c0e`. The real index is empty of staged changes. The candidate includes 21 modified tracked files and 52 new files. Changed file content totals about 2.9 MB, the estimated incremental Git pack is 2.6 MB, and the complete checkout is 5.0 MB excluding Git metadata. A disposable index was populated to inspect the proposed release while leaving the real index untouched. No commit, push, deployment, purchase, private data migration, or Telegram message was made.

The proposed tree and the blobs reachable from local Git history were checked for excluded file paths, dataset/archive and database signatures, recognizable credential patterns, and hardcoded Mac paths. No matching artifacts were found. This is a pattern-based check and a snapshot of the reviewed changes. The strengthened Git and Docker exclusions cover raw datasets and archives, weights, evidence and temporary recordings, credential files, databases, Python caches and virtual environments. The two licensed video assets and lightweight evaluation files remain included.

Proposed commit message

```text
Prepare Qorgan-AI for the INNOFEST 2026 release
```

## Compatibility and tests

- **Baseline** · 57 tests passed with the original local dependency set.
- **Release candidate** · 57 tests passed under Python 3.11.6 with H.264 FFmpeg configured. One upstream OpenTelemetry deprecation warning. Coverage includes real image and video inference, map rendering, localized evaluation and navigation, risk review, equipment assessments, access isolation and evidence controls.
- **Browser** · Headless Chrome passed licensed replay, slideshow, translated controls and simulated-webcam cleanup using intercepted HTTPS. The public Streamlit URL still needs an after-deployment browser check.
- **Database** · The restricted application role passed the disposable PostgreSQL integration test. Hosted pooler/TLS, bucket and restart acceptance need authorized infrastructure.
- **Evaluation** · A real CPU rerun on 200 images with the patched runtime reproduced all aggregate and per-class metrics. Mean CPU inference was 130.5 ms/image in the isolated recheck on the development host. The original reported 63.0 ms/image describes the earlier runtime. Measure the actual hosted inference interval during rehearsal. The deployment renders the existing lightweight artifacts. The published model was downloaded into a temporary directory and matched the expected SHA-256.
- **Dependencies** · The initial pip-audit found advisory matches. Updated Pillow, Streamlit, PyArrow, FastAPI, Starlette, PyTorch/TorchVision, pytest and the Docker build tools before repeating tests. The audited patched Python 3.11 environment and the resolved Linux x86-64 service dependencies returned no known vulnerabilities in the advisory snapshot. Both pinned Linux CPU wheel URLs responded successfully. Linux wheel resolution and Python/JavaScript syntax checks passed. A Docker daemon was unavailable, so image builds and image-level audits are release-environment checks.
- **Configuration** · Reviewed all requirement files, Linux system packages, container build contexts, Streamlit settings and the Render Blueprint. The managed URLs use HTTPS. Python workers run on the host. Completed videos and records use Supabase with configured credentials. An in-flight job can be interrupted by a worker restart.

## Hosting and approval

[Cloud deployment checklist](CLOUD_DEPLOYMENT_CHECKLIST.md) compares a free Streamlit demo and free-allowance Cloud Run rehearsal, lower-cost Fly.io, and the recommended Render setup. It covers the approved deployment procedure and required versus optional settings. Real data should go through private, host-level management access. Use sample media and an empty test workspace until access, storage, quota and isolation checks are complete.

A push is a separate approval. Verify which branch any existing deployment watches before publishing.

## Proposed staging manifest

The list below includes recovered work from the existing working tree. A marks a new file and M marks a tracked modification.

```text
M	.dockerignore
A	.env.example
M	.gitignore
M	.streamlit/config.toml
M	Dockerfile
M	README.md
M	app.py
A	assets/construction-replay.mp4
A	assets/demo.mp4
A	assets/equipment/LICENSE.txt
A	assets/equipment/bulldozer.png
A	assets/equipment/crane.png
A	assets/equipment/excavator.png
A	assets/evaluation/confusion_matrix.png
A	assets/evaluation/evaluation_metadata.json
A	assets/evaluation/metrics.json
A	assets/evaluation/per_class_performance.png
M	assets/sample_images/CREDITS.md
M	assets/siteguard.css
A	deploy/api.Dockerfile
A	deploy/live.Dockerfile
A	deploy/supabase.sql
A	docs/API.md
A	docs/CLOUD.md
A	docs/CLOUD_DEPLOYMENT_CHECKLIST.md
A	docs/DEPLOYMENT.md
A	docs/EVALUATION.md
A	docs/IMPLEMENTATION_PLAN.md
A	docs/RECOVERY_STATUS.md
A	docs/RELEASE_REVIEW.md
A	docs/evaluation-2026-12-05.json
M	packages.txt
A	render.yaml
M	requirements-dev.txt
A	requirements-service.txt
M	requirements.txt
A	scripts/evaluate.py
M	scripts/fetch_model.py
A	scripts/make_demo_video.py
A	scripts/migrate_sqlite.py
A	services/__init__.py
A	services/api.py
A	services/live.py
A	services/live_assets/index.html
A	services/live_assets/main.js
A	services/live_assets/style.css
A	services/uploads.py
A	services/video.py
A	src/catalogue.py
M	src/database.py
A	src/evidence.py
A	src/i18n/__init__.py
A	src/i18n/strings.txt
M	src/images.py
M	src/inspection.py
A	src/integration_views.py
A	src/live_events.py
A	src/notifications.py
M	src/operations_views.py
A	src/platform_store.py
A	src/platform_views.py
A	src/service_client.py
M	src/views.py
A	src/workflows.py
M	src/zones.py
M	tests/browser_smoke.py
A	tests/live_replay_smoke.py
A	tests/postgres_smoke.py
M	tests/test_operations.py
A	tests/test_phase2.py
A	tests/test_platform.py
A	tests/test_services.py
M	tests/test_streamlit_views.py
```
