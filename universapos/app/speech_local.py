"""Free listening on the shop computer: Whisper large-v3-turbo (MIT) run by sherpa-onnx.

The model is not in the installer. It is downloaded once, when someone chooses it, checked
against its known fingerprint, and then works without internet. Audio never leaves the PC.
"""
import array
import ctypes
import hashlib
import io
import logging
import os
import shutil
import sys
import tarfile
import threading
import urllib.request
import wave

from .db import DATA_DIR

logger = logging.getLogger("universapos.speech")
URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-whisper-turbo.tar.bz2"
SHA256 = "b11acbbcd660b44a8e0df33724feb5aaa709cf65668f2823d59f656312544f22"
SIZE_MB = 537
FOLDER = DATA_DIR / "voices" / "whisper-turbo"
FILES = ("turbo-encoder.int8.onnx", "turbo-decoder.int8.onnx", "turbo-tokens.txt")
NEEDS_GB = 6  # the model takes about 2 GB of memory while the shop keeps running

_state = {"percent": None, "error": ""}
_lock = threading.Lock()
_recognizer = None
_idle = None
IDLE_SECONDS = 900  # then the model's memory is given back to the computer


def _unload() -> None:
    global _recognizer
    with _lock:
        _recognizer = None


def memory_gb() -> float:
    if sys.platform != "win32":
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2 ** 30

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (name, ctypes.c_ulonglong) for name in ("total", "free", "page", "page_free", "virtual", "virtual_free", "extra")]

    status = Status(length=ctypes.sizeof(Status))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status.total / 2 ** 30


def installed() -> bool:
    return all((FOLDER / name).is_file() for name in FILES)


def status() -> dict:
    return {"installed": installed(), "downloading": _state["percent"], "error": _state["error"], "size_mb": SIZE_MB,
            "possible": memory_gb() >= NEEDS_GB - 0.5, "needs_gb": NEEDS_GB}


def install() -> None:
    """Start the download unless it is running or done."""
    with _lock:
        if installed() or _state["percent"] is not None:
            return
        if not status()["possible"]:
            raise ValueError(f"This computer needs at least {NEEDS_GB} GB of memory for free listening.")
        _state.update(percent=0, error="")
        threading.Thread(target=_download, daemon=True).start()


def _download() -> None:
    work = FOLDER.parent / "download"
    try:
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        if shutil.disk_usage(work).free < 3 * 2 ** 30:
            raise ValueError("Free at least 3 GB of disk space first.")
        archive, digest, got = work / "model.tar.bz2", hashlib.sha256(), 0
        with urllib.request.urlopen(URL, timeout=60) as reply, open(archive, "wb") as out:
            total = int(reply.headers.get("content-length") or SIZE_MB * 2 ** 20)
            while chunk := reply.read(1 << 18):
                out.write(chunk)
                digest.update(chunk)
                got += len(chunk)
                _state["percent"] = min(95, got * 95 // total)
        if digest.hexdigest() != SHA256:
            raise ValueError("The download was damaged. Try again.")
        ready = work / "ready"
        ready.mkdir()
        with tarfile.open(archive) as tar:
            for member in tar:
                name = member.name.rsplit("/", 1)[-1]
                if member.isfile() and name in FILES:  # only the three files, written by our own names
                    with tar.extractfile(member) as source, open(ready / name, "wb") as out:
                        shutil.copyfileobj(source, out)
        if not all((ready / name).is_file() for name in FILES):
            raise ValueError("The download did not contain the model.")
        shutil.rmtree(FOLDER, ignore_errors=True)
        os.replace(ready, FOLDER)
    except Exception as exc:  # noqa: BLE001 - shown to the person; the shop is unaffected
        logger.warning("Voice download failed: %s", type(exc).__name__)
        _state["error"] = str(exc) if isinstance(exc, ValueError) else "The download did not finish. Check the internet and try again."
    finally:
        shutil.rmtree(work, ignore_errors=True)
        _state["percent"] = None


def samples(wav_bytes: bytes):
    """(rate, mono samples in -1..1) from 16-bit WAV, which is what the app records for this."""
    try:
        with wave.open(io.BytesIO(wav_bytes)) as sound:
            if sound.getsampwidth() != 2 or sound.getnchannels() != 1:
                raise ValueError("Unsupported audio.")
            frames = array.array("h", sound.readframes(sound.getnframes()))
            return sound.getframerate(), [f / 32768 for f in frames]
    except (wave.Error, EOFError) as exc:
        raise ValueError("Free listening needs a WAV recording.") from exc


def transcribe(wav_bytes: bytes) -> str:
    global _recognizer, _idle
    if not installed():
        raise ValueError("Free listening is not downloaded yet. Open Voice in the assistant and press Download.")
    rate, audio = samples(wav_bytes)
    with _lock:  # one request at a time on a shop computer
        if _recognizer is None:
            import sherpa_onnx
            _recognizer = sherpa_onnx.OfflineRecognizer.from_whisper(
                encoder=str(FOLDER / FILES[0]), decoder=str(FOLDER / FILES[1]), tokens=str(FOLDER / FILES[2]),
                language="ur", task="transcribe", num_threads=max(2, (os.cpu_count() or 4) // 2))
        if _idle:
            _idle.cancel()
        _idle = threading.Timer(IDLE_SECONDS, _unload)
        _idle.daemon = True
        _idle.start()
        stream = _recognizer.create_stream()
        stream.accept_waveform(rate, audio[: rate * 30])  # one recording window of the model
        _recognizer.decode_stream(stream)
        return stream.result.text.strip()
