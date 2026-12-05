FROM python:3.11-slim-bookworm
WORKDIR /app
RUN python -m pip install --no-cache-dir --upgrade pip==26.3 setuptools==84.1.0 \
    && python -m pip install --no-cache-dir fastapi==0.165.1 starlette==1.10.0 uvicorn==0.55.0 \
    && python -m pip check && useradd -m operator
COPY services services
COPY scripts scripts
COPY src src
COPY assets/demo.mp4 assets/construction-replay.mp4 ./assets/
USER operator
CMD ["sh","-c","exec uvicorn services.live:app --host 0.0.0.0 --port ${PORT:-10000} --limit-concurrency 16"]
