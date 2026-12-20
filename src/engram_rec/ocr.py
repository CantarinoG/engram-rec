"""OCR via the tesseract CLI."""
from __future__ import annotations

import os
import shutil
import subprocess


def check_available(langs: str) -> None:
    if not shutil.which("tesseract"):
        raise RuntimeError("tesseract not found; install tesseract-ocr")
    out = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout.split()
    missing = [l for l in langs.split("+") if l not in out]
    if missing:
        raise RuntimeError(f"tesseract language data missing: {', '.join(missing)}")


def ocr(image: bytes, langs: str = "por+eng") -> str:
    proc = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", langs, "--psm", "3"],
        input=image, capture_output=True, timeout=120,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},  # one core, not a burst across all
        start_new_session=True,  # Ctrl+C on the daemon must not kill an in-flight OCR
    )
    if proc.returncode != 0:
        raise RuntimeError(f"tesseract failed: {proc.stderr.decode(errors='replace')[:200]}")
    return proc.stdout.decode(errors="replace").strip()
