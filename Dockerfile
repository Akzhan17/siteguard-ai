FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SITEGUARD_DEVICE=cpu \
    SITEGUARD_PUBLIC_DEMO=1 \
    SITEGUARD_DB=/home/siteguard/data/inspections.sqlite3 \
    YOLO_CONFIG_DIR=/home/siteguard/.config \
    MPLCONFIGDIR=/home/siteguard/.config/matplotlib

RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates fonts-dejavu-core libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m -u 1000 siteguard

WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --upgrade pip==26.3 setuptools==84.1.0 \
    && python -m pip install -r requirements.txt \
    && python -m pip check

COPY --chown=1000:1000 app.py README.md LICENSE ./
COPY --chown=1000:1000 .streamlit ./.streamlit
COPY --chown=1000:1000 assets ./assets
COPY --chown=1000:1000 docs/evaluation-2026-12-05.json ./docs/evaluation-2026-12-05.json
COPY --chown=1000:1000 src ./src
COPY --chown=1000:1000 scripts ./scripts
RUN mkdir -p /app/models && chown 1000:1000 /app/models
USER 1000
RUN python -m scripts.fetch_model

EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:7860/_stcore/health', timeout=3).close()"]
CMD ["python", "-m", "streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=7860"]
