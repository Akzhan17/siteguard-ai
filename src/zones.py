from datetime import datetime, timezone
from hashlib import sha256
from itertools import combinations

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

Point = tuple[int, int]
Polygon = tuple[Point, ...]


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _intersects(a, b, c, d):
    def on_segment(start, end, point):
        return all(min(start[i], end[i]) <= point[i] <= max(start[i], end[i]) for i in range(2))

    first, second, third, fourth = _cross(a, b, c), _cross(a, b, d), _cross(c, d, a), _cross(c, d, b)
    return (
        first * second < 0 and third * fourth < 0
        or first == 0 and on_segment(a, b, c)
        or second == 0 and on_segment(a, b, d)
        or third == 0 and on_segment(c, d, a)
        or fourth == 0 and on_segment(c, d, b)
    )


def parse_polygon(text: str) -> Polygon:
    try:
        points = tuple(tuple(int(value.strip()) for value in line.split(","))
                       for line in text.splitlines() if line.strip())
    except ValueError:
        raise ValueError("Enter whole-number X,Y percentages, one vertex per line.") from None
    if len(points) >= 2 and points[0] == points[-1]:
        points = points[:-1]
    if not 3 <= len(points) <= 20 or any(len(p) != 2 or not all(0 <= v <= 100 for v in p) for p in points):
        raise ValueError("Enter 3–20 vertices with X and Y percentages between 0 and 100.")
    if len(set(points)) != len(points):
        raise ValueError("Polygon vertices must be distinct.")
    edges = list(zip(points, (*points[1:], points[0])))
    for (a, b), (c, d) in combinations(edges, 2):
        if {a, b}.isdisjoint((c, d)) and _intersects(a, b, c, d):
            raise ValueError("Order the vertices around a polygon with no crossing edges.")
    area = sum(_cross((0, 0), a, b) for a, b in edges)
    if area == 0 or any(_cross(points[i - 1], point, points[(i + 1) % len(points)]) == 0
                        for i, point in enumerate(points)):
        raise ValueError("Choose a polygon with an area and distinct corners.")
    return points


def zone_workers(report: dict, polygon: Polygon) -> list[dict]:
    size = report["image_size"]
    contour = np.array(polygon, dtype=np.float32)
    workers = []
    # These workers are derived exclusively from YOLO person detections.
    for worker in report["workers"]:
        person = worker["person"]
        x1, _, x2, y2 = person["box"]
        foot = ((x1 + x2) / 2, y2)
        point = (100 * foot[0] / size["width"], 100 * foot[1] / size["height"])
        workers.append({
            "worker_id": worker["worker_id"], "confidence": person["confidence"],
            "box": person["box"], "foot_xy": foot,
            "inside": cv2.pointPolygonTest(contour, point, False) >= 0,
        })
    return workers


def zone_incident(report: dict, polygon: Polygon, occupied: list[dict]) -> dict:
    first = polygon.index(min(polygon))
    ordered = polygon[first:] + polygon[:first]
    canonical = min(ordered, (ordered[0], *reversed(ordered[1:])))
    identifier = sha256(f"{report['inspection_id']}:{canonical}".encode()).hexdigest()[:24]
    return {
        "id": identifier, "inspection_id": report["inspection_id"], "filename": report["filename"],
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "type": "Danger zone occupancy", "method": "2D bounding-box foot point",
        "review_status": "Pending Review",
        "image_size": report["image_size"], "polygon_percent": polygon, "workers_inside": occupied,
    }


def draw_zone(image: Image.Image, polygon: Polygon | None = None, workers=(), *, grid=False, locale="en", red=False) -> Image.Image:
    width, height = image.size
    line = max(2, round(max(image.size) / 400))
    from src.images import overlay_font
    from src.i18n import translate
    font = overlay_font(max(13, round(max(image.size) / 65)))

    def pixels(point):
        return min(width - 1, round(point[0] * width / 100)), min(height - 1, round(point[1] * height / 100))

    overlay = Image.new("RGBA", image.size)
    draw = ImageDraw.Draw(overlay)
    if grid:
        for percent in range(10, 100, 10):
            x, y = pixels((percent, percent))
            draw.line((x, 0, x, height), fill=(255, 255, 255, 135), width=line)
            draw.line((0, y, width, y), fill=(255, 255, 255, 135), width=line)
            for anchor in ((x + 3, 3), (3, y + 3)):
                draw.text(anchor, str(percent), fill="white", font=font, stroke_width=2, stroke_fill="#151515")
    if polygon:
        vertices = [pixels(point) for point in polygon]
        fill, outline = ((255, 40, 42, 65), "#ff615f") if red else ((255, 128, 43, 65), "#ff994f")
        draw.polygon(vertices, fill=fill, outline=outline, width=line * 2)
        if grid:
            for index, vertex in enumerate(vertices, 1):
                draw.text(vertex, str(index), fill="white", font=font, stroke_width=2, stroke_fill="#171717")
    output = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(output)
    for worker in workers:
        color = "#ff645c" if worker["inside"] else "#72e0b7"
        draw.rectangle(tuple(worker["box"]), outline=color, width=line)
        x, y = worker["foot_xy"]
        draw.ellipse((x - 2 * line, y - 2 * line, x + 2 * line, y + 2 * line), fill=color)
        draw.text(tuple(worker["box"][:2]), f"{translate('Worker', locale)} {worker['worker_id']}", font=font,
                  fill=color, stroke_width=2, stroke_fill="#171717")
    return output
