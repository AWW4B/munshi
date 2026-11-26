"""Tesseract as a subprocess: one page in (a PNG on standard input), word boxes with confidences out (TSV).

The program is found, in this order, in $MUNSHI_TESSERACT_DIR (the installer sets it), on PATH, then in X:\\IDES\\tesseract
(the development machine) and the usual install folders. Nothing is imported from it: it is a separate process, so its memory
(about 150 MB for Urdu) is returned to the system the moment a page is done.
"""

from __future__ import annotations

import csv
import io
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

EXE = "tesseract.exe" if sys.platform == "win32" else "tesseract"
DEV_DIRS = (r"X:\IDES\tesseract", r"C:\Program Files\Tesseract-OCR", r"C:\Program Files (x86)\Tesseract-OCR")


class OcrUnavailable(RuntimeError):
    """Tesseract (or its Urdu model) is not installed on this computer."""


class OcrFailed(RuntimeError):
    pass


@dataclass
class Word:
    left: int
    top: int
    width: int
    height: int
    conf: float          # 0-100
    text: str
    line: int = 0        # the reader's own line number (a hint only: rows are rebuilt from positions)

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def bottom(self) -> int:
        return self.top + self.height

    @property
    def cx(self) -> float:
        return self.left + self.width / 2

    @property
    def cy(self) -> float:
        return self.top + self.height / 2


def find_tesseract() -> tuple[Path, Path] | None:
    """(program, tessdata folder) or None."""
    candidates: list[Path] = []
    if os.environ.get("MUNSHI_TESSERACT_DIR"):
        candidates.append(Path(os.environ["MUNSHI_TESSERACT_DIR"]))
    found = shutil.which("tesseract")
    if found:
        candidates.append(Path(found).parent)
    candidates += [Path(p) for p in DEV_DIRS]
    for folder in candidates:
        exe = folder / EXE
        if exe.is_file():
            data = folder / "tessdata"
            if data.is_dir():
                return exe, data
    return None


class TesseractEngine:
    """Reads Urdu and English together (-l urd+eng). Only the languages that are installed are asked for."""

    def __init__(self, exe: Path | None = None, tessdata: Path | None = None, psm: int = 6, timeout: float = 240.0):
        if exe is None:
            located = find_tesseract()
            if located is None:
                raise OcrUnavailable("Reading photos needs Tesseract, which is not installed on this computer.")
            exe, tessdata = located
        self.exe, self.tessdata, self.psm, self.timeout = Path(exe), Path(tessdata or Path(exe).parent / "tessdata"), psm, timeout
        self.languages = [lang for lang in ("urd", "eng") if (self.tessdata / f"{lang}.traineddata").is_file()]
        if not self.languages:
            raise OcrUnavailable("The Urdu and English reading models are missing from the Tesseract folder.")

    @property
    def has_urdu(self) -> bool:
        return "urd" in self.languages

    def recognise(self, image: Image.Image, lang: str | None = None, psm: int | None = None) -> list[Word]:
        """Words of one picture. `lang` narrows the languages ("eng" for a strip of numbers); `psm` changes how the page is divided."""
        buf = io.BytesIO()
        image.save(buf, "PNG", compress_level=1)
        langs = [x for x in (lang or "+".join(self.languages)).split("+") if x in self.languages] or self.languages
        command = [str(self.exe), "stdin", "stdout", "--tessdata-dir", str(self.tessdata), "-l", "+".join(langs), "--psm", str(psm or self.psm),
                   "--oem", "1", "-c", "preserve_interword_spaces=1", "-c", "tessedit_create_tsv=1"]
        env = {**os.environ, "OMP_THREAD_LIMIT": "2", "TESSDATA_PREFIX": str(self.tessdata)}
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            done = subprocess.run(command, input=buf.getvalue(), capture_output=True, timeout=self.timeout, env=env, creationflags=flags, check=False)
        except subprocess.TimeoutExpired as exc:
            raise OcrFailed("Reading this page took too long. Try a smaller or clearer photo.") from exc
        except OSError as exc:
            raise OcrUnavailable(f"Tesseract could not be started ({exc.strerror or type(exc).__name__}).") from exc
        if done.returncode != 0:
            raise OcrFailed("The reader stopped on this page.")
        return parse_tsv(done.stdout.decode("utf-8", "replace"))


def parse_tsv(text: str) -> list[Word]:
    """Word rows (level 5) of Tesseract's TSV output."""
    words: list[Word] = []
    reader = csv.reader(io.StringIO(text), delimiter="\t", quoting=csv.QUOTE_NONE)
    for row in reader:
        if len(row) < 12 or row[0] != "5":
            continue
        try:
            conf = float(row[10])
            word = Word(int(row[6]), int(row[7]), int(row[8]), int(row[9]), conf, row[11].strip(), line=int(row[2]) * 1000 + int(row[4]) * 100 + int(row[5]))
        except ValueError:
            continue
        if word.text and conf >= 0:
            words.append(word)
    return words


class FakeEngine:
    """A reader that returns fixed words: for tests and for trying the screens without Tesseract."""

    languages = ["urd", "eng"]
    has_urdu = True

    def __init__(self, words: list[Word] | list[tuple] | None = None, error: Exception | None = None, delay: float = 0.0, strips=None):
        self.words = [w if isinstance(w, Word) else Word(*w) for w in (words or [])]
        self.error, self.delay, self.calls, self.strips, self.requests = error, delay, 0, strips, []

    def recognise(self, image: Image.Image, lang: str | None = None, psm: int | None = None) -> list[Word]:
        import time

        self.calls += 1
        self.requests.append({"lang": lang, "psm": psm, "size": image.size})
        if lang is not None or psm is not None:           # a second look at strips of cells: only scripted answers, else nothing
            return list(self.strips(image, lang)) if self.strips else []
        if self.delay:
            time.sleep(self.delay)
        if self.error:
            raise self.error
        return list(self.words)
