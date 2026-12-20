"""Perceptual hashing, text similarity and frame storage."""
from __future__ import annotations

import io
import re
import time
from pathlib import Path

from PIL import Image


def dhash(png: bytes, size: int = 8) -> int:
    img = Image.open(io.BytesIO(png)).convert("L").resize((size + 1, size), Image.LANCZOS)
    px = img.tobytes()  # mode "L": one byte per pixel
    bits = 0
    for row in range(size):
        for col in range(size):
            bits = (bits << 1) | (px[row * (size + 1) + col] > px[row * (size + 1) + col + 1])
    return bits


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


_WORD = re.compile(r"\w+")


def text_similarity(a: str, b: str) -> float:
    """Jaccard similarity of word sets; cheap and robust to OCR jitter."""
    wa, wb = set(_WORD.findall(a.lower())), set(_WORD.findall(b.lower()))
    if not wa and not wb:
        return 1.0
    return len(wa & wb) / len(wa | wb)


def save_webp(png: bytes, frames_dir: Path, ts: float, max_width: int) -> Path:
    img = Image.open(io.BytesIO(png)).convert("RGB")
    if img.width > max_width:
        img = img.resize((max_width, round(img.height * max_width / img.width)), Image.LANCZOS)
    day = time.strftime("%Y-%m-%d", time.localtime(ts))
    path = frames_dir / day / f"{int(ts * 1000)}.webp"
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, "WEBP", quality=70)
    return path
