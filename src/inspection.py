from time import perf_counter

from src.images import annotate, quality_notes
from src.model_loader import load_model
from src.reports import make_report
from src.safety import assess_workers


def inspect_image(image, filename, threshold, locale="en"):
    started = perf_counter()
    model = load_model()
    notes = quality_notes(image)
    detections = model.detect(image, threshold)
    workers = assess_workers(detections, image.size, quality_ok=not notes)
    report = make_report(filename, image.size, threshold, model, detections, workers, notes,
                         perf_counter() - started)
    return report, annotate(image, detections, workers, locale)
