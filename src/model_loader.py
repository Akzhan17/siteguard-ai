import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock

import streamlit as st

from scripts.fetch_model import DEFAULT_PATH, fetch_model, verified
from src.detection import HELMET, LABELS, PERSON, VEST, Detection

LOG = logging.getLogger(__name__)
_DOWNLOAD_LOCK = Lock()


class ModelError(RuntimeError):
    pass


@dataclass
class PPEModel:
    model: object
    labels: dict[int, str]
    device: str
    name: str
    lock: Lock = field(default_factory=Lock)

    def detect(self, image, threshold: float) -> list[Detection]:
        try:
            with self.lock:
                result = self.model.predict(
                    image, conf=threshold, imgsz=640, max_det=200, verbose=False,
                    device=self.device, save=False,
                )[0]
                boxes = result.boxes.data.cpu().tolist()
        except Exception:
            LOG.exception("PPE inference failed")
            raise ModelError("Inference failed. Try another photo or restart with SITEGUARD_DEVICE=cpu.") from None
        width, height = image.size
        detections = []
        for x1, y1, x2, y2, confidence, class_id in boxes:
            label = self.labels.get(int(class_id))
            box = max(0.0, x1), max(0.0, y1), min(width, x2), min(height, y2)
            if label and box[0] < box[2] and box[1] < box[3]:
                detections.append(Detection(label, confidence, box))
        return detections


@st.cache_resource(show_spinner=False, max_entries=1)
def _load(path: str, file_version: int, device: str, stock: bool) -> PPEModel:
    if stock and not verified(Path(path)):
        raise ModelError("Checkpoint verification failed. Run python -m scripts.fetch_model to replace it.")
    # Only trusted operator-supplied weights can reach this loader.
    try:
        import torch
        from ultralytics import YOLO

        if device == "auto":
            device = "cuda:0" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
        if device == "cpu":
            cpu_threads = max(1, min(4, os.cpu_count() or 1))
            torch.set_num_threads(cpu_threads)
        model = YOLO(path)
        if model.task != "detect":
            raise ModelError("The checkpoint must be a YOLO object detector.")
        labels = {}
        for index, label in model.names.items():
            normalized = " ".join(label.lower().replace("-", " ").replace("_", " ").split())
            if normalized in LABELS:
                labels[index] = LABELS[normalized]
        if not {PERSON, HELMET, VEST}.issubset(labels.values()):
            raise ModelError("The checkpoint must detect people, helmets and safety vests.")
        return PPEModel(model, labels, device, Path(path).name)
    except ModelError:
        raise
    except Exception:
        LOG.exception("Could not load the PPE detector")
        raise ModelError("The PPE detector could not load. Check the dependencies and checkpoint instructions.") from None


def load_model() -> PPEModel:
    override = os.environ.get("SITEGUARD_MODEL")
    path = Path(override).expanduser().resolve() if override else DEFAULT_PATH
    if path.suffix.lower() != ".pt":
        raise ModelError("Unsupported checkpoint format. Use trusted Ultralytics .pt detection weights.")
    if override and not path.is_file():
        raise ModelError("PPE checkpoint missing. Run python -m scripts.fetch_model and retry.")
    try:
        if not path.is_file():
            with _DOWNLOAD_LOCK:
                if not path.is_file():
                    path = fetch_model()
        version = path.stat().st_mtime_ns
    except (OSError, ValueError) as error:
        LOG.warning("Checkpoint setup failed: %s", type(error).__name__)
        raise ModelError("The PPE checkpoint could not be downloaded or verified. Check network access and retry.") from None
    return _load(str(path), version, os.getenv("SITEGUARD_DEVICE", "auto"), not override)
