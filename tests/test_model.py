import pytest

from scripts.fetch_model import DEFAULT_PATH, ROOT
from src.images import decode_image
from src.inspection import inspect_image
from src.model_loader import ModelError, load_model


@pytest.mark.skipif(not DEFAULT_PATH.exists(), reason="Run python -m scripts.fetch_model for real CPU inference.")
def test_real_cpu_inference(monkeypatch):
    monkeypatch.setenv("SITEGUARD_DEVICE", "cpu")
    monkeypatch.delenv("SITEGUARD_MODEL", raising=False)
    image = decode_image((ROOT / "assets" / "sample_images" / "bridge.jpg").read_bytes())
    report, annotated = inspect_image(image, "bridge.jpg", 0.35)
    assert report["device"] == "cpu"
    assert report["summary"]["people"] > 0
    assert report["summary"]["helmets"] > 0
    assert report["summary"]["vests"] > 0
    assert annotated.tobytes() != image.tobytes()
    assert all(0 <= d["box"][0] < d["box"][2] <= image.width for d in report["detections"])
    assert all(0 <= d["box"][1] < d["box"][3] <= image.height for d in report["detections"])
    assert load_model() is load_model()


def test_missing_and_incompatible_formats(monkeypatch, tmp_path):
    monkeypatch.setenv("SITEGUARD_MODEL", str(tmp_path / "missing.pt"))
    with pytest.raises(ModelError, match="checkpoint missing"):
        load_model()
    monkeypatch.setenv("SITEGUARD_MODEL", str(tmp_path / "wrong.onnx"))
    with pytest.raises(ModelError, match="Unsupported"):
        load_model()


def test_default_checkpoint_fetches_once_and_surfaces_network_failure(monkeypatch, tmp_path):
    from src import model_loader

    path = tmp_path / DEFAULT_PATH.name
    monkeypatch.delenv("SITEGUARD_MODEL", raising=False)
    monkeypatch.setattr(model_loader, "DEFAULT_PATH", path)
    calls = []

    def fetch():
        calls.append(True)
        if len(calls) == 1:
            raise OSError("network unavailable")
        path.touch()
        return path

    monkeypatch.setattr(model_loader, "fetch_model", fetch)
    monkeypatch.setattr(model_loader, "_load", lambda source, *_: source)
    with pytest.raises(ModelError, match="could not be downloaded"):
        load_model()
    assert load_model() == load_model() == str(path)
    assert len(calls) == 2
