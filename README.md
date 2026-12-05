---
title: Qorgan-AI
emoji: 🦺
colorFrom: gray
colorTo: orange
sdk: docker
app_port: 7860
license: agpl-3.0
pinned: false
---

# Qorgan-AI

Qorgan-AI is a computer vision platform for construction safety and risk management, prepared for **INNOFEST QYZYLORDA 2026**.

- **Live Demo** analyzes an uploaded MP4 for people, helmets, vests, supported missing PPE and restricted-zone occupancy. Edit the preset polygon against the first frame, then select **Start Demo**. The annotated playback shows synchronized counts and events.
- **AI Inspection** and **Danger Zone** provide separate photo workflows. Observations enter **Risk Management** automatically for human review, with three severity levels and downloadable reports.
- **Construction Map** combines source-linked projects and explicitly fictional demo scenarios. **Equipment Health** and **Inspection History** keep assessment and inspection records accessible.
- **Risk Management → Telegram** lets operators check the bot connection, send an approved test, and enable automatic High-risk notifications for AI Inspection, Danger Zone and Live Demo. Automatic notifications show the current review status. Set the token and approved chat IDs in Streamlit Secrets.

## Online demonstration

Deploy `app.py` from the existing GitHub repository on Streamlit Community Cloud using **Python 3.11**. The public demo runs photo and short video inference on the Streamlit host with no separate processing service. Packages in `packages.txt` include FFmpeg for H.264 playback. Live Demo accepts MP4 clips up to 30 seconds and 20 MB. Demo sessions use an isolated workspace.

For deployment and optional authorized storage, see the [cloud checklist](docs/CLOUD_DEPLOYMENT_CHECKLIST.md). For hosted private evidence and Telegram credentials, use the host's secret settings.

## Model and assets

Inference uses the pinned [BuildVision Hazards v0.3 model](https://huggingface.co/constructelligence/construction-site-safety-hazards). The host verifies the model checksum when it downloads the checkpoint. The [demo media credits](assets/sample_images/CREDITS.md) cover included photos and clips. The repository is licensed under [AGPL-3.0](LICENSE).

The system samples prerecorded video and flags observations for review. The polygon uses image coordinates. Results support human safety review and do not establish real-world distances or predict accidents.
