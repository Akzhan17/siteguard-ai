"""Opaque private evidence keys for operator-configured Supabase storage."""
import os
import re
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import Request, build_opener
from src.service_client import NoRedirect
from uuid import uuid4

from scripts.fetch_model import ROOT


def save_evidence(data, media_type, suffix):
    if suffix not in (".jpg", ".png", ".mp4"):
        raise ValueError("Unsupported evidence format.")
    key = f"{uuid4().hex}{suffix}"
    endpoint = os.getenv("QORGAN_STORAGE_URL")
    if endpoint:
        path = _storage_url(endpoint, key)
        request = Request(path, data=data, headers=_headers(media_type), method="POST")
        with build_opener(NoRedirect()).open(request, timeout=30):
            pass
    elif os.getenv("QORGAN_LOCAL_EVIDENCE") == "1":
        root = Path(os.getenv("QORGAN_EVIDENCE_DIR", str(ROOT / "data" / "evidence")))
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (root / key).open("xb") as file:
            file.write(data)
    else:
        return None
    return key


def _storage_url(endpoint, key):
    origin = urlsplit(endpoint)
    if (origin.scheme != "https" or not origin.hostname or origin.username or origin.password
            or origin.query or origin.fragment or origin.path.strip("/")):
        raise ValueError("Object storage requires an HTTPS endpoint.")
    bucket = os.environ["QORGAN_STORAGE_BUCKET"]
    return f"{endpoint.rstrip('/')}/storage/v1/object/{quote(bucket, safe='')}/{quote(key, safe='')}"


def _headers(media_type):
    token = os.environ["QORGAN_STORAGE_TOKEN"]
    return {"Authorization": f"Bearer {token}", "apikey": token, "Content-Type": media_type}


def read_evidence(key, limit):
    if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{32}\.(jpg|png|mp4)", key):
        raise ValueError("Invalid evidence reference.")
    endpoint = os.getenv("QORGAN_STORAGE_URL")
    if endpoint:
        url = _storage_url(endpoint, key).replace("/storage/v1/object/", "/storage/v1/object/authenticated/", 1)
        request = Request(url, headers=_headers("application/octet-stream"))
        with build_opener(NoRedirect()).open(request, timeout=30) as file:
            data = file.read(limit + 1)
    elif os.getenv("QORGAN_LOCAL_EVIDENCE") == "1":
        root = Path(os.getenv("QORGAN_EVIDENCE_DIR", str(ROOT / "data" / "evidence")))
        with (root / key).open("rb") as file:
            data = file.read(limit + 1)
    else:
        raise ValueError("Private evidence storage is unavailable.")
    if len(data) > limit:
        raise ValueError("Evidence exceeds the download size limit.")
    return data
