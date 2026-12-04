"""Fetch and verify SiteGuard AI's public, pinned checkpoint."""
import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
MODEL_NAME = "buildvision-hazards-v0.3.pt"
REVISION = "79673cff5a8bb249fc8ec9cca3daa19e2ef95191"
MODEL_URL = (
    "https://huggingface.co/constructelligence/construction-site-safety-hazards/"
    f"resolve/{REVISION}/{MODEL_NAME}"
)
MODEL_SHA256 = "ab31a6b2ddcd21a081d6393a11e8062a058c218c333be11481fc0678a9c67e2e"
DEFAULT_PATH = ROOT / "models" / MODEL_NAME


def verified(path: Path) -> bool:
    if not path.is_file():
        return False
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest() == MODEL_SHA256


def fetch_model() -> Path:
    if verified(DEFAULT_PATH):
        return DEFAULT_PATH
    DEFAULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=DEFAULT_PATH.parent, delete=False) as target:
        staging = Path(target.name)
    try:
        with urlopen(MODEL_URL, timeout=60) as response, staging.open("wb") as target:
            while chunk := response.read(1024 * 1024):
                target.write(chunk)
        if not verified(staging):
            raise ValueError("Checkpoint SHA-256 mismatch.")
        os.replace(staging, DEFAULT_PATH)
    finally:
        staging.unlink(missing_ok=True)
    return DEFAULT_PATH


if __name__ == "__main__":
    print(fetch_model())
