import io

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

from src.detection import HELMET, NO_HELMET, NO_VEST, PERSON, VEST, Detection
from src.i18n import translate
from src.safety import COMPLIANT, REVIEW, Worker

MAX_MB = 12
MAX_PIXELS = 24_000_000
MAX_SIDE = 1600
MIN_SIDE = 160
FORMATS = {"JPEG", "PNG"}
OVERLAY = {
    HELMET: "#56d7ae", VEST: "#79baff", NO_HELMET: "#ff8b80", NO_VEST: "#ff8b80",
}
WORKER_OVERLAY = {COMPLIANT: "#69e2b9", REVIEW: "#ffd08c"}


class ImageError(ValueError):
    pass


def decode_image(data: bytes) -> Image.Image:
    if len(data) > MAX_MB * 1024 * 1024:
        raise ImageError(f"Choose an image smaller than {MAX_MB} MB.")
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in FORMATS:
                raise ImageError("Choose a JPG, JPEG or PNG image.")
            if image.width * image.height > MAX_PIXELS:
                raise ImageError("Choose an image with at most 24 megapixels.")
            if min(image.size) < MIN_SIDE:
                raise ImageError(f"Choose a sharper photo at least {MIN_SIDE} pixels on both sides.")
            image = ImageOps.exif_transpose(image)
            if "A" in image.getbands() or "transparency" in image.info:
                rgba = image.convert("RGBA")
                image = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba)
            rgb = image.convert("RGB")
            rgb.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
            return rgb
    except Image.DecompressionBombError:
        raise ImageError("The image dimensions are too large.") from None
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as error:
        if isinstance(error, ImageError):
            raise
        raise ImageError("The file is unreadable. Upload a valid JPG, JPEG or PNG image.") from None


def quality_notes(image: Image.Image) -> list[str]:
    preview = image.copy()
    preview.thumbnail((640, 640))
    gray = cv2.cvtColor(np.asarray(preview), cv2.COLOR_RGB2GRAY)
    notes = []
    if gray.mean() < 35 or gray.mean() > 240 or gray.std() < 12:
        notes.append("Low contrast or extreme exposure may hide protective equipment.")
    if cv2.Laplacian(gray, cv2.CV_64F).var() < 22:
        notes.append("The photo may be too blurred for reliable PPE screening.")
    return notes


def overlay_font(size):
    for name in ("DejaVuSans.ttf", "Arial Unicode.ttf", "Arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def annotate(image: Image.Image, detections: list[Detection], workers: list[Worker], locale="en") -> Image.Image:
    output = image.copy()
    draw = ImageDraw.Draw(output)
    scale = max(2, round(max(output.size) / 440))
    font = overlay_font(max(11, round(max(output.size) / 67)))
    labels = []
    for worker in workers:
        labels.append((worker.person.box, f"{translate('Worker', locale)} {worker.worker_id} · {worker.person.confidence:.0%}",
                       WORKER_OVERLAY.get(worker.status, "#ff9f9f")))
    for item in detections:
        if item.label != PERSON:
            labels.append((item.box, f"{translate(item.label, locale)} · {item.confidence:.0%}", OVERLAY[item.label]))

    for (x1, y1, x2, y2), _, color in labels:
        draw.rectangle((x1, y1, min(x2, output.width - 1), min(y2, output.height - 1)), outline=color, width=scale)

    occupied = []
    for (x1, y1, x2, _), text, color in labels:
        label_width = draw.textlength(text, font=font) + 10
        label_height = draw.textbbox((0, 0), text, font=font)[3] + 7
        candidates = [
            (x1, y1 - label_height), (x2 + 2, y1), (x1 - label_width - 2, y1),
            (x1, y1 - 2 * label_height), (x1, y1 + label_height),
        ]
        best = None
        least_overlap = float("inf")
        for x, y in candidates:
            left = max(0, min(x, output.width - label_width))
            top = max(0, min(y, output.height - label_height))
            right, bottom = left + label_width, top + label_height
            overlap = sum(
                max(0, min(right, other_right) - max(left, other_left))
                * max(0, min(bottom, other_bottom) - max(top, other_top))
                for other_left, other_top, other_right, other_bottom in occupied
            )
            if overlap < least_overlap:
                best = left, top, right, bottom
                least_overlap = overlap
            if overlap == 0:
                break
        occupied.append(best)
        draw.rectangle(best, fill=color)
        draw.text((best[0] + 5, best[1] + 2), text, font=font, fill="#101827")
    return output
