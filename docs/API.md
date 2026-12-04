# Qorgan-AI Processing API

Use `Authorization: Bearer <QORGAN_API_KEY>` for operational routes. Send raw image/video bytes with the relevant Content-Type. No browser token is required by the Live UI. Its server acts as the authenticated API client.

| Method and path | Behavior |
| --- | --- |
| GET `/health` | Public liveness only. |
| GET `/api/v1/models` | Pinned model metadata and PPE mode. |
| POST `/api/v1/inspect/image` | JPEG/PNG. Optional query includes filename, threshold, persist, project ID, and polygon vertices in X,Y percent. Returns inspection JSON and Base64 PNG. |
| POST `/api/v1/inspect/video` | MP4. Optional filename, confidence threshold, supported model, PPE or PPE-with-polygon mode, and project ID. Returns 202 with queue ID. |
| GET `/api/v1/jobs/{id}` | Queued, running, complete, or failed. Includes percentage progress. |
| GET `/api/v1/jobs/{id}/result` | Finished report with timestamps and model observation counts. |
| GET `/api/v1/jobs/{id}/video` | Annotated sampled MP4. |
| GET `/api/v1/operations` | Recent operational incidents and equipment and alert snapshots for authenticated clients. |

Unsupported uploads return 415, oversized uploads 413, invalid files 422, busy video queue 429, and unavailable inference 503. Use one API worker for the bounded in-process queue. Authenticated operational reports still need human verification.

Bearer tokens own a workspace. The primary service key maps to the existing shared operator workspace named `local`. Additional independent API clients may be configured with a server-only JSON object in `QORGAN_WORKSPACE_TOKENS` mapping distinct workspace names to unique random bearer tokens. Job lookup checks this binding for queued jobs, saved reports and evidence downloads. Operators who share the same credential intentionally share all jobs in its workspace. The Live browser receives neither the API key nor a database credential.

For licensed operators, POST /frame on Live accepts a JPEG, the X-Qorgan-Action frame header, a locale (kk/ru/en), optional polygon, and an optional camera feed identifier and cooldown (2–3600 seconds). Browser replay sets demo=true; the server rejects persistence and feed registration in replay mode. Automatic camera proposals store category, observed count, timestamp and pending-review status when the operator enables saving. They appear in the live_events field of the authorized operations response. Repeated positive frames are suppressed until a clear observation and the cooldown allow a new event. These proposals do not send notifications.

Project IDs on inspection requests must belong to the authenticated workspace's registered sites. Public catalogue IDs cannot be used. The operations response includes registered site IDs and display names for the Live selector. Clips and camera events can remain unassigned. Camera proposals can be selected as evidence in the central risk register. Recorded-video uploads are capped at 48,000,000 bytes and body reads expire after 60 seconds. Live serves both the licensed live-action clip and the credited photo slideshow as bundled media.

A newly stored zone detection has review status Pending Review. The management app requires an authorized operator and reviewer name to confirm the incident and stores the reviewer and time. Open and resolved workflow status are retained for historical records.
