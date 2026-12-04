"""Create the credited photo slideshow source for the Live demo."""
import os
import shutil
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path

import cv2
from scripts.fetch_model import ROOT

if __name__ == "__main__":
    target = ROOT / "assets" / "demo.mp4"
    with TemporaryDirectory() as directory:
        staged = Path(directory) / "slideshow.mp4"
        writer = cv2.VideoWriter(str(staged), cv2.VideoWriter_fourcc(*"mp4v"), 4, (640, 426))
        if not writer.isOpened():
            raise RuntimeError("OpenCV MP4 encoding is unavailable.")
        try:
            for name in ("bridge.jpg", "earthworks.jpg"):
                image = cv2.imread(str(ROOT / "assets" / "sample_images" / name))
                image = cv2.resize(image, (640, 426), interpolation=cv2.INTER_AREA)
                for _ in range(12):
                    writer.write(image)
        finally:
            writer.release()
        ffmpeg = os.getenv("QORGAN_FFMPEG") or shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError("Install FFmpeg or set QORGAN_FFMPEG.")
        subprocess.run([ffmpeg, "-nostdin", "-loglevel", "error", "-y", "-i", str(staged),
                        "-vf", "format=yuv420p", "-c:v", "libx264", "-movflags", "+faststart", str(target)],
                       check=True)
