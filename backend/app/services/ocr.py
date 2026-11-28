"""Bounded, local OCR for raster PDF pages."""
import csv
from dataclasses import dataclass
from io import StringIO
from math import sqrt
import os
from pathlib import Path
import subprocess
import sys
from shutil import which
from time import perf_counter

import pymupdf


@dataclass(frozen=True)
class OCRResult:
    text: str = ""
    status: str = "unreadable"
    elapsed_ms: float = 0


def needs_ocr(page, text):
    if sum(char.isalnum() for char in text) >= 24:
        return False
    area = page.rect.get_area()
    return bool(area and any((pymupdf.Rect(image["bbox"]) & page.rect).get_area() >= .25 * area
                             for image in page.get_image_info()))


def recognize(page, settings):
    started = perf_counter()

    def result(text="", status="unreadable"):
        return OCRResult(text, status, round((perf_counter() - started) * 1000, 2))

    scale = min(settings.ocr_dpi / 72, sqrt(settings.ocr_max_pixels / max(1, page.rect.get_area())))
    if scale <= 0 or page.rect.is_infinite:
        return result(status="unreadable")
    try:
        image = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csGRAY, alpha=False)
        image.set_dpi(max(1, round(scale * 72)), max(1, round(scale * 72)))
        if image.width * image.height > settings.ocr_max_pixels + 10000:
            return result(status="image_limit")
        executable = settings.tesseract_cmd
        if not executable:
            candidate = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Tesseract-OCR" / "tesseract.exe"
            executable = str(candidate) if os.name == "nt" and candidate.is_file() else "tesseract"
        embedded = not settings.tesseract_cmd and not which(executable)
        tessdata = settings.ocr_tessdata_path or os.environ.get("TESSDATA_PREFIX", "")
        if not tessdata and embedded:
            tessdata = str(Path(__file__).resolve().parents[3] / ".tools" / "tessdata")
        if embedded and not all((Path(tessdata) / f"{lang}.traineddata").is_file()
                                for lang in settings.ocr_languages.split("+")):
            return result(status="missing_tesseract")
        command = ([sys.executable, str(Path(__file__).with_name("ocr_worker.py")), settings.ocr_languages, tessdata]
                   if embedded else [executable, "stdin", "stdout", "-l", settings.ocr_languages, "--psm", "3",
                                     *(["--tessdata-dir", tessdata] if tessdata else []), "tsv"])
        proc = subprocess.run(
            command,
            input=image.tobytes("png"), capture_output=True, timeout=settings.ocr_timeout_seconds,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env={key: os.environ[key] for key in ("PATH", "SystemRoot", "TEMP", "TMP", "TESSDATA_PREFIX")
                 if key in os.environ},
        )
    except FileNotFoundError:
        return result(status="missing_tesseract")
    except subprocess.TimeoutExpired:
        return result(status="timeout")
    except (OSError, ValueError, RuntimeError):
        return result(status="failed")
    if proc.returncode:
        return result(status="failed")
    if embedded:
        text = proc.stdout.decode("utf-8", "replace").strip()
        return result(text, "recognized_unscored") if sum(char.isalnum() for char in text) >= 6 else result()
    lines = {}
    scores = []
    for row in csv.DictReader(StringIO(proc.stdout.decode("utf-8", "replace")), delimiter="\t"):
        word = (row.get("text") or "").strip()
        if not word or row.get("level") != "5":
            continue
        try:
            confidence = float(row["conf"])
        except (KeyError, ValueError, TypeError):
            continue
        key = tuple(row.get(field) for field in ("page_num", "block_num", "par_num", "line_num"))
        lines.setdefault(key, []).append(word)
        scores.append(confidence)
    text = "\n".join(" ".join(words) for words in lines.values())
    if not text or sum(char.isalnum() for char in text) < 6:
        return result()
    return result(text, "low_quality" if sum(scores) / len(scores) < 65 else "recognized")
