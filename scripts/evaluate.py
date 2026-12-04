"""Evaluate only the shared positive PPE classes on a locally supplied validation split."""
import argparse
from collections import Counter
import hashlib
import json
import platform
from random import Random
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from scripts.fetch_model import DEFAULT_PATH, MODEL_SHA256, REVISION, verified
from src.detection import PERSON, HELMET, VEST
from src.platform_store import Workspace

SOURCE = "https://docs.ultralytics.com/datasets/detect/construction-ppe/"
MAPPING = {0: HELMET, 2: VEST, 5: PERSON}
SEED = 2026


def evaluate(root, output, persist=False):
    from ultralytics import YOLO
    from ultralytics.models.yolo.detect import DetectionValidator
    import torch
    import ultralytics
    from src.model_loader import _load
    if not verified(DEFAULT_PATH):
        raise ValueError("Install the pinned checkpoint with python -m scripts.fetch_model.")
    detector = _load(str(DEFAULT_PATH), DEFAULT_PATH.stat().st_mtime_ns, "cpu", True)
    ids = {label: index for index, label in detector.labels.items()}
    mapped_ids = [ids[label] for label in MAPPING.values()]

    class MappedValidator(DetectionValidator):
        def postprocess(self, predictions):
            processed = super().postprocess(predictions)
            for index, detections in enumerate(processed):
                classes = detections["cls"]
                keep = torch.isin(classes, classes.new_tensor(mapped_ids))
                processed[index] = {key: values[keep] for key, values in detections.items()}
            return processed
    names = yaml.safe_load((root / "data.yaml").read_text())["names"]
    if {index: names[index] for index in MAPPING} != {0: "helmet", 2: "vest", 5: "Person"}:
        raise ValueError("The supplied release has a different class mapping.")
    photos = sorted(p for p in (root / "images/val").iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    if len(photos) != 200 or len({p.stem for p in photos}) != 200:
        raise ValueError("Expected the 200-image November 2026 Construction-PPE validation split.")
    photos = sorted(Random(SEED).sample(photos, 200))
    output.parent.mkdir(parents=True, exist_ok=True)
    metadata_path = output.with_name("evaluation_metadata.json")
    matrix_path = output.with_name("confusion_matrix.png")
    chart_path = output.with_name("per_class_performance.png")
    if any(path.exists() for path in (output, metadata_path, matrix_path, chart_path)):
        raise FileExistsError("Choose a fresh output directory for this evaluation.")
    digest = hashlib.sha256()
    counts = Counter()
    with TemporaryDirectory() as folder:
        base = Path(folder)
        for sub in ("images", "labels"):
            (base / sub).mkdir()
        for photo in photos:
            (base / "images" / photo.name).symlink_to(photo.resolve())
            label = root / "labels/val" / (photo.stem + ".txt")
            raw = label.read_bytes()
            digest.update(photo.name.encode() + hashlib.sha256(photo.read_bytes()).digest() + hashlib.sha256(raw).digest())
            lines = []
            for line in raw.decode().splitlines():
                code, *coords = line.split()
                if len(coords) != 4 or not all(0 <= float(x) <= 1 for x in coords):
                    raise ValueError(f"Invalid annotation in {label.name}")
                if int(code) in MAPPING:
                    name = MAPPING[int(code)]
                    counts[name] += 1
                    lines.append(" ".join([str(ids[name]), *coords]))
            (base / "labels" / label.name).write_text("\n".join(lines))
        if set(counts) != set(MAPPING.values()):
            raise ValueError("A target class is missing from the validation split.")
        config = base / "data.yaml"
        config.write_text(yaml.safe_dump(dict(path=str(base), train="images", val="images", names=detector.model.names)))
        result = YOLO(DEFAULT_PATH).val(validator=MappedValidator, data=str(config), device="cpu",
                                       imgsz=640, batch=1, workers=0, conf=.001, iou=.7, max_det=200,
                                       seed=SEED, plots=True, project=str(base / "runs"), verbose=False)
        metrics = dict(precision=float(result.box.mp), recall=float(result.box.mr),
                       f1=float(result.box.f1.mean()), map50=float(result.box.map50), map50_95=float(result.box.map))
        per_class = {}
        for index, model_id in enumerate(result.ap_class_index):
            precision, recall, map50, map50_95 = result.class_result(index)
            per_class[detector.labels[int(model_id)]] = dict(
                precision=float(precision), recall=float(recall), f1=float(result.box.f1[index]),
                map50=float(map50), map50_95=float(map50_95),
            )
        names = list(per_class)
        confusion = result.confusion_matrix
        indices = [ids[name] for name in names] + [confusion.nc]
        matrix = confusion.matrix[indices][:, indices].astype(int)
        if matrix.sum(axis=0)[:-1].tolist() != [counts[name] for name in names]:
            raise ValueError("The confusion matrix does not account for all mapped annotations.")
        save_charts(matrix, names, per_class, matrix_path, chart_path)
    record = dict(source=SOURCE, model=DEFAULT_PATH.name, checkpoint_sha256=MODEL_SHA256, split="validation",
                  validation_sha256=digest.hexdigest(), images=len(photos), classes=dict(counts), metrics=metrics,
                  per_class=per_class, cpu_ms_per_image={key: float(value) for key, value in result.speed.items()})
    metadata = dict(dataset="Ultralytics Construction-PPE", dataset_version="2026-11", license="CC BY 4.0",
                    source=SOURCE, split="validation", images=len(photos), seed=SEED,
                    selection="All 200 published validation images. No separate test split.",
                    mapping={index: {"model_label": label, "model_index": ids[label]} for index, label in MAPPING.items()},
                    model=DEFAULT_PATH.name, model_revision=REVISION, checkpoint_sha256=MODEL_SHA256,
                    validation_sha256=digest.hexdigest(), independence_established=False,
                    device="cpu", machine=platform.machine(), system=platform.system(), python=platform.python_version(),
                    ultralytics=ultralytics.__version__, torch=str(torch.__version__),
                    image_size=640, batch=1, workers=0, candidate_confidence=.001, nms_iou=.7,
                    max_detections=200, confusion_matrix=dict(confidence=.25, match_iou=.45,
                        labels=[*names, "Background"], rows="predicted", columns="true", counts=matrix.tolist()))
    with output.open("x") as target:
        json.dump(record, target, indent=2)
    with metadata_path.open("x") as target:
        json.dump(metadata, target, indent=2)
    if persist:
        store = Workspace("local")
        identifier = "construction-ppe-val-" + digest.hexdigest()
        store.add("dataset", dict(name="Construction-PPE (mapped validation subset)", version="2026-11",
                  source=SOURCE, stats=dict(images=len(photos), annotations=sum(counts.values()), classes=dict(counts),
                  splits=dict(train=0, validation=len(photos), test=0))), identifier=identifier)
        store.add("evaluation", dict(**record, dataset_id=identifier))


def save_charts(matrix, names, per_class, matrix_path, chart_path):
    from matplotlib.figure import Figure

    labels = [*names, "Background"]
    figure = Figure(figsize=(6, 5), layout="constrained")
    axes = figure.subplots()
    heatmap = axes.imshow(matrix, cmap="Blues")
    axes.set(xticks=range(len(labels)), xticklabels=labels, yticks=range(len(labels)), yticklabels=labels,
             xlabel="True label", ylabel="Predicted label", title="Detection confusion matrix")
    for row in range(len(labels)):
        for column in range(len(labels)):
            count = matrix[row, column]
            axes.text(column, row, str(count), ha="center", va="center",
                      color="white" if count > matrix.max() / 2 else "black")
    figure.colorbar(heatmap, ax=axes)
    figure.savefig(matrix_path, dpi=150)

    figure = Figure(figsize=(7, 4), layout="constrained")
    axes = figure.subplots()
    for index, key in enumerate(("precision", "recall", "f1", "map50", "map50_95")):
        axes.bar([position + (index - 2) * .16 for position in range(len(names))],
                 [per_class[name][key] for name in names], width=.16,
                 label=("Precision", "Recall", "F1", "mAP50", "mAP50–95")[index])
    axes.set(xticks=range(len(names)), xticklabels=names, ylim=(0, 1.05), title="Performance by class")
    axes.legend(loc="lower center", ncol=5, bbox_to_anchor=(.5, -0.25))
    figure.savefig(chart_path, dpi=150)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--persist", action="store_true")
    args = parser.parse_args()
    evaluate(args.dataset, args.output, args.persist)
