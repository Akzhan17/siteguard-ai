---
title: SiteGuard AI
emoji: 🦺
colorFrom: gray
colorTo: orange
sdk: docker
app_port: 7860
license: agpl-3.0
pinned: false
---

# SiteGuard AI

**Smart Vision. Safer Construction. Protected Lives.**

SiteGuard AI is an image-based PPE screening tool for the Construction Digital Solutions category at **INNOFEST QYZYLORDA 2026**. Construction supervisors and safety officers can upload a photo, review worker-level helmet and vest findings, and download a report for follow-up. The prototype is designed for Qyzylorda Region, Kazakhstan.

## Why it exists

Manual observation is essential on a construction site, but checking every photo for helmets and high-visibility vests takes time. SiteGuard AI highlights the workers and PPE evidence in an image and records the cases that merit human review.

## Features

- Dashboard with inspection totals, worker status distribution, daily activity, compliance ratio and recent reports.
- JPG, JPEG and PNG upload with a preview, a confidence slider, and six credited construction photos for jury demos.
- CPU inference, automatic CUDA or Apple MPS selection when available, side-by-side annotations, and per-detection scores.
- Structured JSON reports with worker-level status, evidence, bounding boxes, model metadata and inspection time.
- SQLite history with report details, four-way comparison and deletion. Submitted images are kept in live session memory for viewing. The database stores reports and filenames.

- Danger-zone monitoring checks the bottom center of each YOLO person box against an operator-defined polygon. Edit perimeter vertices as X,Y percentages using the image grid. The origin is top-left, and the boundary counts as inside. Flagged observations can be logged and resolved in the incident register.
- A daily risk register multiplies severity, likelihood and exposure (each 1–5). Priorities are Low 1–14, Moderate 15–39, High 40–74 and Critical 75–125. Pending and in-progress issues become overdue after their due date in Qyzylorda. Inspected issues can remain open until closed.
- Equipment health shows labeled simulated crane, bulldozer and excavator readings with visible thresholds. A normal status has zero flags, Watch has one and Service review has two or more. Engine hours provide context.
- Safety Reports exports a selected inspection and the current workspace's incident history, risks, equipment samples and recommendations. Original inspection JSON and annotated PNG downloads are also available.

## Architecture

```text
Streamlit dashboard and inspection views
    → Pillow validation, orientation and RGB conversion
    → OpenCV exposure, contrast and blur checks
    → Cached Ultralytics YOLOv8s detections
    → Worker-to-PPE matching and compliance assessment
    → Pillow annotations and JSON reports
    → SQLite history and Plotly dashboard
```

Python runs all components in one Streamlit process. The primary deployment target is Streamlit Community Cloud on Python 3.11. The original Docker configuration remains available for an alternate deployment. App copy is kept in the view layer, separate from inference and storage, to make Kazakh and Russian translations feasible.

## AI model and dataset

The pretrained checkpoint is **Constructelligence BuildVision Hazards v0.3**, a YOLOv8s detector fine-tuned from COCO. The application uses the checkpoint's `person`, `hardhat`, `safety vest`, `no-hardhat` and `no-safety vest` classes. The model publisher releases the weights under AGPL-3.0. The model download is pinned to one Hugging Face revision and checked against SHA-256. [Model card and source](https://huggingface.co/constructelligence/construction-site-safety-hazards)

The publisher reports using Construction Site Safety, construction-safety-gsnvb (Roboflow 100), PPE detection 1, PPE_Dectection v4 and excavators-czvg9 (Roboflow 100) for training, and lists the training data license as CC BY 4.0. This project consumes the published weights and does not distribute those datasets. [Publisher's training notes](https://huggingface.co/constructelligence/construction-site-safety-hazards#training)

### How the assessment works

1. YOLO predicts object classes, bounding boxes and confidence scores in one inference pass. The default detection threshold is **0.35**.
2. SiteGuard AI estimates each worker's head and torso regions from the person box. It scores candidate PPE detections by overlap and distance from the region center. Close matches across multiple workers remain unresolved.
3. A worker is **Compliant** when both items have clear positive matches. **Missing helmet**, **Missing safety vest**, and **Missing both** require matched visual evidence from the corresponding missing-PPE class at confidence **0.50 or higher**. An unobserved, conflicting, or ambiguous item remains uncertain. If one item has a supported flag and the other is uncertain, the report retains both facts.
4. The inspection status prioritizes potential violations. If there are none, any uncertainty or a photo with zero people yields **Needs manual review**. Dashboard compliance is compliant workers divided by all detected workers. There is no percentage when the denominator is zero.

Matching thresholds live in `src/ppe_association.py`. Report coordinates refer to the orientation-corrected, resized analysis image. Per-object scores indicate model confidence and should be interpreted alongside the photo.

## Deploy to Streamlit Community Cloud

The app runs from `app.py` in the repository root. Select **Python 3.11** to use the pinned Linux x86_64 CPU wheels. `packages.txt` supplies OpenCV's Linux system libraries, and `.streamlit/config.toml` sets the visual theme and upload size. Source and asset paths resolve relative to the app. The default checkpoint is fetched on the first inference when absent, verified by SHA-256, and cached on disk and in memory. The public model download requires outbound HTTPS access to Hugging Face and its CDN. [Community Cloud dependencies](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies)

1. Create an empty GitHub repository named **siteguard-ai** in the team account. Use the existing SiteGuard repository if one already exists. In a dedicated project directory, run `git init -b main` if the project does not have its own Git root. Confirm `git rev-parse --show-toplevel` points at this project before staging files.
2. Stage the deployment source, check the staged file list, commit, and push. Replace `OWNER` with the GitHub user or organization. Use your actual remote and branch if the repository already has them.

   ```sh
   git add app.py src scripts assets tests .streamlit/config.toml \
     .gitignore .dockerignore Dockerfile requirements.txt requirements-dev.txt packages.txt LICENSE README.md
   git diff --cached --name-only
   git commit -m "Finish SiteGuard AI and configure Streamlit Community Cloud"
   git remote add origin https://github.com/OWNER/siteguard-ai.git
   git push -u origin main
   ```

   Exclude credentials, `.venv/`, caches, SQLite data and model weights. GitHub blocks regular Git files larger than 100 MiB. The current checkpoint is about 22 MB, and the pinned public download keeps it out of Git. [GitHub file limits](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github)

3. Sign in at [share.streamlit.io](https://share.streamlit.io/) and connect the GitHub account. Create an app with repository `OWNER/siteguard-ai`, branch `main`, and main file path `app.py`. In **Advanced settings**, choose **Python 3.11** and add these top-level settings in **Secrets**. They are ordinary configuration values. No API credentials are needed.

   ```toml
   SITEGUARD_PUBLIC_DEMO = "1"
   SITEGUARD_DEVICE = "cpu"
   ```

4. Deploy. Review the cloud build and runtime logs for Python dependency installation, OpenCV imports and startup. Set viewer access to public. Open the generated HTTPS URL while signed out and run **AI Inspection → Use a sample → Earthworks**. Check annotated PNG and JSON downloads, then open **Danger Zones**, reuse the inspection and record a zone incident. Confirm the incident and a test risk issue appear in **Safety Reports**, and verify that a second signed-out browser session has a separate workspace. [Official deployment steps](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)

SQLite initializes its tables automatically and keeps the existing inspection format. The default database is `data/inspections.sqlite3`. On Community Cloud, the filesystem can be reset and anonymous workspace records are available only within the same live session. Export reports before leaving. Only set `SITEGUARD_PUBLIC_DEMO=0` on a deployment protected by team access controls. A durable installation needs a writable persistent location configured with `SITEGUARD_DB` or a durable database service.

| Setting | Purpose |
| --- | --- |
| `SITEGUARD_PUBLIC_DEMO` | Set to `1` for session-isolated public workspaces. |
| `SITEGUARD_DEVICE` | Default `auto`. Use `cpu` for Community Cloud. |
| `SITEGUARD_DB` | Optional writable SQLite path. |
| `SITEGUARD_MODEL` | Optional path to trusted Ultralytics `.pt` weights with compatible labels. Used only when explicitly configured. |

## Automated verification

The tests run in-process and do not require a web server. The explicit fetch command makes the real inference test runnable before performing the suite.

```sh
python -m pip install -r requirements-dev.txt
python -m scripts.fetch_model
python -m pytest -q
python -m pip check
```

After deployment, the existing Playwright smoke test can check the public HTTPS app. Install Playwright Chromium with `python -m playwright install chromium` and run `SITEGUARD_TEST_URL=https://YOUR-SUBDOMAIN.streamlit.app python tests/browser_smoke.py`. Use a demo deployment with session isolation enabled.

## Limitations

- Small, occluded or cropped workers, unusual poses, poor lighting and clutter can reduce detection and matching quality. Closely packed workers may need manual review.
- Bounding boxes and statuses apply to visible evidence. The prototype cannot certify site safety, confirm PPE standards or evaluate the entire site.
- The pretrained checkpoint has yet to be validated against a representative Qyzylorda construction dataset. The demo photos illustrate application behavior and cannot establish local accuracy.
- Danger-zone checks use 2D photo coordinates. Image perspective, occlusion, and cropped boxes can shift the estimated foot point. The feature does not predict crane fall zones.
- Equipment thresholds are illustrative and there is no live telemetry or validated predictive maintenance.
- SQLite is suitable for this single-instance prototype. The public demo should be used with the supplied samples or images approved for upload.

## Demo script for the jury

| Time | Action and narration |
| --- | --- |
| 0–10 s | Open **AI Inspection**. “SiteGuard AI screens a single construction photo for workers and PPE.” |
| 10–20 s | Choose **Use a sample → Earthworks** and click **Analyze Safety** at 0.35. “YOLO produces the boxes live. Our application connects each helmet or vest observation to the relevant worker.” |
| 20–40 s | Point to the original and annotated images, the flagged workers and the manual-review row. “A potential violation uses visible missing-PPE evidence. Weak or overlapping evidence goes to review.” |
| 40–60 s | Download the JSON and open **Inspection History**. “This report records the detections, evidence and worker-level outcomes for follow-up.” |

Use **Bridge foundation** as an alternate that illustrates clear PPE matches and manual review. Built-in images are credited in [Photo credits](assets/sample_images/CREDITS.md).

## Team contributions and roadmap

| Component | Contribution |
| --- | --- |
| Pretrained AI | Constructelligence supplied the model weights. Ultralytics supplied the YOLO runtime. |
| Competition implementation | Image validation, model integration, PPE association, inspection reporting, visualization, storage, frontend and deployment packaging. |
| Team roster | Add the competition team's 2–3 participant names and assigned roles before submission. |

Next steps are field validation in Kazakhstan, video and multi-camera inference, supervisor-reviewed alerts, site-level trends and integration with construction management platforms.

The public demo source is packaged for AGPL-3.0 distribution. Sample photography follows its separate source terms. [AGPL license text](LICENSE)
