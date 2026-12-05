"""Bounded, sampled video inspection using the existing PPE detector."""
import os
from collections import Counter
from dataclasses import asdict
from math import isfinite
from pathlib import Path
from time import perf_counter
from uuid import uuid4
import shutil
import subprocess

import cv2
from PIL import Image, ImageDraw
from numpy import asarray

from src.detection import HELMET, NO_HELMET, NO_VEST, PERSON, VEST
from src.i18n import translate
from src.images import annotate, overlay_font, quality_notes
from src.model_loader import load_model
from src.observations import DEFAULT_RULES, RISK_COLORS, RISK_LEVELS, observation_counts
from src.platform_store import timestamp
from src.safety import assess_workers, summarize
from src.zones import draw_zone, zone_workers


DEMO_BYTES = 20_000_000
DEMO_DURATION = 30


def _metadata(capture, *, demo):
    width, height, fps, frames = (capture.get(prop) for prop in (
        cv2.CAP_PROP_FRAME_WIDTH, cv2.CAP_PROP_FRAME_HEIGHT, cv2.CAP_PROP_FPS, cv2.CAP_PROP_FRAME_COUNT
    ))
    duration = DEMO_DURATION if demo else 120
    if (not capture.isOpened() or not all(isfinite(value) for value in (width, height, fps, frames))
            or not 1 <= fps <= (60 if demo else 120) or not 0 < frames <= fps * duration):
        raise ValueError("Choose a readable MP4 video up to 30 seconds long." if demo else
                         "Choose a readable MP4 video up to two minutes long.")
    if not (2 <= width <= (1920 if demo else 3840) and 2 <= height <= (1920 if demo else 2160)):
        raise ValueError("Unsupported video dimensions.")
    return width, height, fps, int(frames)


def demo_preview(source):
    capture = cv2.VideoCapture(str(source))
    try:
        _metadata(capture, demo=True)
        decoded, frame = capture.read()
        if not decoded:
            raise ValueError("The video contains no readable frames.")
        image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        image.thumbnail((960, 960))
        return image
    finally:
        capture.release()


def _demo_overlay(image, counts, summary, observations, zone_count, rules, locale):
    draw = ImageDraw.Draw(image)
    font = overlay_font(max(10, min(18, image.width // 32)))
    lines = [
        (" · ".join(f"{translate(label, locale)} {counts[label]}" for label in (PERSON, HELMET, VEST)), "#ffffff"),
        (" · ".join(f"{translate(label, locale)} {counts[label]}" for label in (NO_HELMET, NO_VEST)), "#ff8b80"),
        (f"{translate('Workers inside zone', locale)} {zone_count}", "#ff615f" if zone_count else "#ffffff"),
        (f"{translate('Compliant', locale)} {summary['compliant']}", "#52d6a7"),
        (f"{translate('Manual review', locale)} {summary['unresolved']}", "#ffd561"),
    ]
    ranked = Counter()
    for category, count in observations.items():
        ranked[rules[category]] += count
    for level in RISK_LEVELS:
        if ranked[level]:
            lines.append((f"{translate(level, locale)} · {ranked[level]}", RISK_COLORS[level]))
    spacing = font.size + 4
    for index, (label, color) in enumerate(lines):
        y = 4 + index * spacing
        box = draw.textbbox((5, y), label, font=font)
        draw.rectangle((2, y, min(image.width, box[2] + 4), y + spacing), fill="#172034")
        draw.text((5, y), label, fill=color, font=font)


def inspect_video(source: Path, output: Path, filename, threshold, progress, polygon=None, locale="en",
                  *, demo=False, rules=None):
    ffmpeg = os.getenv("QORGAN_FFMPEG") or shutil.which("ffmpeg")
    if demo and not ffmpeg:
        raise ValueError("Browser-compatible video encoding failed.")
    started = perf_counter()
    capture = cv2.VideoCapture(str(source))
    writer = None
    try:
        width, height, fps, frames = _metadata(capture, demo=demo)
        scale = min(1.0, 960 / max(width, height))
        resized = (max(2, int(width * scale) // 2 * 2), max(2, int(height * scale) // 2 * 2))
        sample_rate = max(1, round(fps / 2 if demo else fps))
        writer = cv2.VideoWriter(str(output), cv2.VideoWriter_fourcc(*"mp4v"), fps / sample_rate, resized)
        if not writer.isOpened():
            raise ValueError("MP4 encoding is unavailable.")
        model = load_model()
        events, frames_analyzed, detection_count, flagged = [], 0, 0, 0
        occupied_previous = False
        previous = set()
        last_event = {}
        rules = rules or DEFAULT_RULES
        timeline = []
        confidence_sum = 0.0
        maximum_confidence = 0.0
        for index in range(frames):
            if not capture.grab():
                if demo:
                    raise ValueError("The uploaded video ended before all frames could be read.")
                break
            if index % sample_rate:
                continue
            decoded, frame = capture.retrieve()
            if not decoded:
                if demo:
                    raise ValueError("The uploaded video ended before all frames could be read.")
                continue
            frame = cv2.resize(frame, resized, interpolation=cv2.INTER_AREA)
            image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            detections = model.detect(image, threshold)
            workers = assess_workers(detections, image.size, quality_ok=not (demo and quality_notes(image)))
            summary = summarize(detections, workers)
            frames_analyzed += 1
            detection_count += len(detections)
            confidence_sum += sum(item.confidence for item in detections)
            maximum_confidence = max(maximum_confidence, max((item.confidence for item in detections), default=0))
            flagged += summary["violations"]
            if summary["violations"] and not demo:
                events.append({"type": "PPE observation", "timestamp_seconds": round(index / fps, 3),
                               "potential_violations": summary["violations"],
                               "max_detection_confidence": max(d.confidence for d in detections)})
            annotated = annotate(draw_zone(image, polygon, red=True) if demo else image, detections, workers, locale)
            occupied = []
            if polygon:
                zone_report = {"image_size": {"width": resized[0], "height": resized[1]},
                               "workers": [asdict(worker) for worker in workers]}
                zone_people = zone_workers(zone_report, polygon)
                occupied = [worker for worker in zone_people if worker["inside"]]
                if occupied and not occupied_previous and not demo:
                    events.append({"type": "Danger zone occupancy", "timestamp_seconds": round(index / fps, 3),
                                   "workers_inside": occupied, "review_status": "Pending Review"})
                occupied_previous = bool(occupied)
                if not demo:
                    annotated = draw_zone(annotated, polygon, zone_people, locale=locale)
            if demo:
                categories = observation_counts(asdict(worker) for worker in workers)
                if occupied:
                    categories["Danger zone occupancy"] = len(occupied)
                stamp = round(index / fps, 3)
                for category, count in categories.items():
                    if category not in previous and stamp - last_event.get(category, -30) >= 2:
                        events.append({"type": category, "timestamp_seconds": stamp, "count": count,
                                       "level": rules[category], "review_status": "Pending Review"})
                        last_event[category] = stamp
                previous = set(categories)
                counts = Counter(item.label for item in detections)
                timeline.append({"timestamp_seconds": stamp, "counts": dict(counts), "inside": len(occupied),
                                 "compliant": summary["compliant"], "uncertain": summary["unresolved"]})
                _demo_overlay(annotated, counts, summary, categories, len(occupied), rules, locale)
            writer.write(cv2.cvtColor(asarray(annotated), cv2.COLOR_RGB2BGR))
            progress(min(99, int(100 * (index + 1) / frames)))
        if not frames_analyzed:
            raise ValueError("The video contains no readable frames.")
    finally:
        capture.release()
        if writer is not None:
            writer.release()
    if ffmpeg:
        converted = output.with_name("browser.mp4")
        conversion = subprocess.run(
            [ffmpeg, "-nostdin", "-loglevel", "error", "-y", "-i", str(output),
             "-an", "-c:v", "libx264", "-threads", "2", "-pix_fmt", "yuv420p",
             "-maxrate", "4M", "-bufsize", "4M", "-movflags", "+faststart", str(converted)],
            capture_output=True, timeout=90, check=False,
        )
        if conversion.returncode != 0:
            converted.unlink(missing_ok=True)
            raise ValueError("Browser-compatible video encoding failed.")
        converted.replace(output)
    report = {
        "schema_version": 1, "inspection_id": uuid4().hex, "created_at": timestamp(), "filename": filename,
        "inspection_type": "Video", "source_type": "Uploaded recording", "model": model.name, "device": model.device,
        "confidence_threshold": threshold, "analysis_seconds": round(perf_counter() - started, 2),
        "sampled_frames": frames_analyzed, "seconds_between_samples": sample_rate / fps,
        "detection_observations": detection_count, "potential_ppe_observations": flagged,
        "confidence_summary": {"mean": confidence_sum / detection_count if detection_count else None,
                               "max": maximum_confidence if detection_count else None},
        "unique_workers": None, "compliance_rate": None, "review_status": "Pending Review", "polygon_percent": polygon, "events": events,
    }
    if demo:
        report.update(source_type="Live Demo", frame_timeline=timeline)
    return report
