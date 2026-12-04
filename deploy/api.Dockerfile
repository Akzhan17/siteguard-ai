FROM python:3.11-slim-bookworm
ENV PYTHONUNBUFFERED=1 SITEGUARD_DEVICE=cpu YOLO_CONFIG_DIR=/tmp/yolo
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libgl1 libglib2.0-0 ca-certificates fonts-dejavu-core && rm -rf /var/lib/apt/lists/*
COPY requirements*.txt ./
RUN python -m pip install --no-cache-dir --upgrade pip==26.3 setuptools==84.1.0 \
    && python -m pip install --no-cache-dir -r requirements-service.txt && python -m pip check
COPY scripts scripts
COPY src src
COPY services services
RUN python -m scripts.fetch_model && useradd -m operator && mkdir -p data && chown operator data
USER operator
CMD ["sh","-c","exec uvicorn services.api:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1 --limit-concurrency 12"]
