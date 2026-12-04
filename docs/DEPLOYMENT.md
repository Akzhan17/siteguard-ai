# Qorgan-AI deployment

The repository and Streamlit entrypoint keep their existing names. Use Python 3.11. The management app can run independently in an anonymous, session-isolated demo with local CPU photo inference. Private operations require operator-configured authentication. No deployment or remote migration is initiated by the app itself.

For the public HTTPS deployment sequence, private database setup, credentials and acceptance checks, follow [Cloud deployment checklist](CLOUD_DEPLOYMENT_CHECKLIST.md).

## Services and commands

Install the base dependencies for the main app and the service dependencies for FastAPI and Live. On Debian use the packages in `packages.txt`. Also install FFmpeg on the processing host for H.264 browser playback. The photo demo works with the verified checkpoint downloaded on demand.

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt -r requirements-service.txt
python -m scripts.fetch_model
python -m pytest -q
```

Use separate terminals or process supervisors. Export the relevant settings in each process before starting it. The following bind-address defaults are suitable for development and reverse proxies on the same machine.

```sh
python -m streamlit run app.py
python -m uvicorn services.api:app --host 127.0.0.1 --port 8001 --workers 1
python -m uvicorn services.live:app --host 127.0.0.1 --port 8002
```

For local development, the management and Live processes can use `QORGAN_AI_URL=http://127.0.0.1:8001`. At separate hosts use an HTTPS origin. Deploy the API and Live behind TLS, with proxy-level request and rate limits. A browser webcam requires HTTPS outside loopback. The API must remain private to authorized operators and services. Give camera operators an authorized browser source and avoid relaying arbitrary RTSP addresses. An IP camera requires an authorized gateway or a locally managed virtual camera. Live automatically samples frames sequentially, initially every two seconds. Continuous RTSP ingest requires a separate gateway.

### Streamlit Community Cloud

1. Publish the reviewed changes to the **existing** GitHub repository only after owner approval. Keep the repository name and existing branch convention.
2. Select `app.py` in the linked Community Cloud app and Python 3.11. Community Cloud reads `requirements.txt`, `packages.txt`, and `.streamlit/config.toml`.
3. For a public demonstration omit all private service and database settings. The signed-out demo uses its own SQLite scope. For an operational instance restrict the app at the hosting/identity layer, then add `QORGAN_ADMIN_KEY` and a PostgreSQL URL in the app's top-level Secrets. Add the service origin and bearer key for remote inference. Public app viewers must never share the authenticated operator workspace.
4. Deploy only after owner approval. Verify logs and then run a signed-out smoke test against the assigned HTTPS URL. Verify a separate session has no access to the private workspace. Confirm the sample inference and downloadable report.
5. Place the inference service on a separate host sized for OpenCV, Torch and one active video job. Increase resources after measuring peak memory and processing latency with representative video. Deploy Live independently and point it at the same API.

[Community Cloud deployment](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)
[Community Cloud secrets](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)

## Configuration

Use `.env.example` as a reference. Environment values are injected by the process supervisor. Streamlit Community Cloud exports top-level Secrets fields to the process.

| Setting | Process and purpose |
| --- | --- |
| `QORGAN_ADMIN_KEY` | Management app. High-entropy operator key for the shared private workspace. Use a private deployment or an identity proxy for per-user authorization and rate limiting. |
| `QORGAN_DATABASE_URL` | Management and API. PostgreSQL connection for private records. Use a least-privilege database role and TLS verification appropriate to the provider. |
| `QORGAN_AI_URL` | Management and Live. Private service HTTPS origin. |
| `QORGAN_API_KEY` | API and its two server-side clients. Bearer key. It is never embedded in Live JavaScript. |
| `QORGAN_LIVE_KEY` | Live. HTTP Basic password behind TLS. Username is an operator label. |
| `QORGAN_CORS_ORIGINS` | Optional comma-separated HTTPS origins for direct browser API clients. Default denies cross-origin requests. |
| `QORGAN_STORAGE_URL`, `QORGAN_STORAGE_BUCKET`, `QORGAN_STORAGE_TOKEN` | Optional Supabase endpoint, private bucket, and scoped server token. Keep the bucket private and review the bucket's access policy and retention. |
| `QORGAN_LOCAL_EVIDENCE`, `QORGAN_EVIDENCE_DIR` | Development fallback only. Set the first value to `1` to allow local file storage. |
| `QORGAN_TELEGRAM_TOKEN`, `QORGAN_TELEGRAM_CHAT_IDS` | Management only. Telegram bot credential and explicit approved recipients. Store as secrets. |
| `QORGAN_TELEGRAM_HIGH`, `QORGAN_TELEGRAM_COOLDOWN` | Enable reviewed high risks with `1`; cooldown in seconds, default 300. Delivery is explicitly triggered by an operator. |
| `QORGAN_FFMPEG` | Optional explicit FFmpeg executable path. Otherwise the API uses FFmpeg on PATH when available. |
| `SITEGUARD_DB`, `SITEGUARD_DEVICE`, `SITEGUARD_MODEL` | Existing SQLite path, inference device and trusted optional checkpoint override. |

Before using Telegram, confirm the intended recipients and what operational data they may receive. Notifications contain the project name, hazard, priority, reference and corrective action. They omit camera credentials and evidence bytes. Delivery failures and reserved attempts are retained. A repeated, unchanged alert is suppressed, including after a review-state change that leaves its message content unchanged.

## Migration and storage

A SQLite workspace continues to use the original inspections, risk issues and incidents tables. Migration 1 adds a scoped versioned record table and migration marker with no destructive changes. Types include project, risk, equipment, equipment assessment, maintenance, dataset, evaluation, video inspection, notification and settings. Image detections remain attached to the existing inspection JSON rather than being duplicated. Evidence objects use opaque keys and private access. Video job progress and temporary media belong to one running API process. Finished reports persist, and videos survive worker restart only when private storage is configured.

To import legacy private records, take a consistent SQLite backup and confirm the destination before running:

```sh
python -m scripts.migrate_sqlite /path/to/consistent-backup.sqlite3 --scope local
```

The migration copies one scope and skips existing destination IDs. Keep the source backup. Review counts on a staging database first. The legacy 1–125 risk score remains available with its original interpretation. New risks use the configurable 1–25 matrix and retain the selected thresholds at time of proposal.

Community Cloud storage is unsuitable for permanent records. Use PostgreSQL for records and private object storage for durable evidence. Configure retention at the storage provider. Removing an old inspection from the UI does not delete storage-provider objects.

## Validation and limits

- `GET /health` is a liveness check for the API and Live. The processing API exposes OpenAPI at `/docs`. Operational routes require the bearer key.
- Images are capped at 12 MiB with content and dimension checks. MP4 jobs accept up to 48 MB and two minutes. Jobs sample approximately one frame per second and preserve sampled timestamps. The output has no audio. Accumulated counts are frame observations and can include the same worker more than once.
- Live supports an operator-selected webcam and a licensed live-action construction clip and a credited still-photo slideshow. Start monitoring enables sequential inference with a configurable interval and cooldown. Stop monitoring releases the camera. The browser lists timestamped proposed events for review. Recording a camera observation is a separate action. The workspace event list loads on startup and refreshes while saving camera proposals, with a manual refresh available. The 2D polygon does not measure physical distances or predict crane fall zones.
- The demonstration does not validate equipment failure prediction or model performance at a particular site. Formal evaluation records require uploaded statistics or measured results with provenance.
- A shared key is suitable for a small trusted operator group behind an identity layer. Configure identity-provider roles, rate limiting and audit requirements before wider production use. PostgreSQL, object storage, Telegram delivery, actual camera hardware, and cloud release remain integration checks for the operator.
