"""Optional: write chat summaries on the shop computer with a small Qwen model, instead of the paid online model.

Nothing here is in the installer. When someone chooses it, two files are downloaded once and checked against their known
fingerprints: llama.cpp's server (MIT) and Qwen2.5-1.5B-Instruct (Apache 2.0, 4-bit). The server starts when a summary is
due and stops after a quiet spell, so its memory (about 1.5 GB) is only used for a minute or two now and then.
It needs a processor with AVX2; an older computer (a Core 2 Duo, for example) will most likely not run it, and then the
summary falls back to the online model or to the free rules.
"""
import ctypes
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile

from .db import DATA_DIR

logger = logging.getLogger("universapos.summary")
FOLDER = DATA_DIR / "summary"
SERVER_URL = "https://github.com/ggml-org/llama.cpp/releases/download/b12903/llama-b12903-bin-win-cpu-x64.zip"
SERVER_SHA256 = "328492509cdede8aa1c7c0411f3253cab1333c04003370d296a5b23131392b37"
MODEL_URL = "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf"
MODEL_SHA256 = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"
SIZE_MB = 1140
PORT = 8791
IDLE_SECONDS = 240
BOOT_SECONDS = 90

_state = {"percent": None, "error": ""}
_lock = threading.Lock()
_process = None
_idle = None


def _fast_enough() -> bool:
    if sys.platform != "win32":
        return True
    try:
        return bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))  # PF_AVX2_INSTRUCTIONS_AVAILABLE
    except (AttributeError, OSError):
        return False


def installed() -> bool:
    return (FOLDER / "server" / "llama-server.exe").is_file() and (FOLDER / "model.gguf").is_file()


def status() -> dict:
    warning = "" if _fast_enough() else ("This computer's processor is old. The model will most likely not run here; "
                                          "summaries then use the online model or the free rules.")
    return {"installed": installed(), "downloading": _state["percent"], "error": _state["error"], "size_mb": SIZE_MB,
            "warning": warning}


def install() -> None:
    with _lock:
        if installed() or _state["percent"] is not None:
            return
        _state.update(percent=0, error="")
        threading.Thread(target=_download, daemon=True).start()


def _fetch(url: str, sha: str, target, share: tuple) -> None:
    digest, got = hashlib.sha256(), 0
    with urllib.request.urlopen(url, timeout=60) as reply, open(target, "wb") as out:
        total = int(reply.headers.get("content-length") or 1)
        while chunk := reply.read(1 << 18):
            out.write(chunk)
            digest.update(chunk)
            got += len(chunk)
            _state["percent"] = share[0] + min(share[1] - share[0], got * (share[1] - share[0]) // total)
    if digest.hexdigest() != sha:
        raise ValueError("The download was damaged. Try again.")


def _download() -> None:
    work = FOLDER / "download"
    try:
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        if shutil.disk_usage(work).free < 3 * 2 ** 30:
            raise ValueError("Free at least 3 GB of disk space first.")
        _fetch(SERVER_URL, SERVER_SHA256, work / "server.zip", (0, 5))
        _fetch(MODEL_URL, MODEL_SHA256, work / "model.gguf", (5, 98))
        ready = work / "server"
        with zipfile.ZipFile(work / "server.zip") as archive:
            for name in archive.namelist():  # only plain files inside the folder
                if name.endswith("/") or ".." in name or name.startswith("/"):
                    continue
                target = ready / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(name) as source, open(target, "wb") as out:
                    shutil.copyfileobj(source, out)
        if not (ready / "llama-server.exe").is_file():
            raise ValueError("The download did not contain the server.")
        shutil.rmtree(FOLDER / "server", ignore_errors=True)
        os.replace(ready, FOLDER / "server")
        os.replace(work / "model.gguf", FOLDER / "model.gguf")
    except Exception as exc:  # noqa: BLE001 - shown to the person; the shop is unaffected
        logger.warning("Summary model download failed: %s", type(exc).__name__)
        _state["error"] = str(exc) if isinstance(exc, ValueError) else "The download did not finish. Check the internet and try again."
    finally:
        shutil.rmtree(work, ignore_errors=True)
        _state["percent"] = None


def _stop() -> None:
    global _process
    with _lock:
        if _process and _process.poll() is None:
            _process.terminate()
        _process = None


def _start() -> None:
    global _process
    if _process and _process.poll() is None:
        return
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    _process = subprocess.Popen(
        [str(FOLDER / "server" / "llama-server.exe"), "-m", str(FOLDER / "model.gguf"), "--host", "127.0.0.1", "--port", str(PORT),
         "-c", "4096", "-t", str(max(1, (os.cpu_count() or 2) - 1))],
        cwd=str(FOLDER / "server"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
    end = time.time() + BOOT_SECONDS
    while time.time() < end:
        if _process.poll() is not None:
            raise RuntimeError("The summary model did not start on this computer.")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2):
                return
        except OSError:
            time.sleep(1)
    raise RuntimeError("The summary model took too long to start.")


def summarize(old: str, messages: list, limit: int) -> str:
    """Raises when the model is not installed or cannot run; the caller then uses another way."""
    global _idle
    if not installed():
        raise RuntimeError("The summary model is not downloaded.")
    lines = "\n".join(f"{'Shopkeeper' if m['role'] == 'user' else 'Assistant'}: {' '.join(m['text'].split())[:300]}"
                      for m in messages)[-6000:]
    prompt = [{"role": "system", "content": f"You keep notes for a shop assistant. Merge the earlier notes and the new conversation "
               f"into short notes (under {limit // 6} words): what the shopkeeper asked about, what was done, and any names, "
               f"products or figures that a follow-up may need. Plain text only."},
              {"role": "user", "content": f"Earlier notes:\n{old or '(none)'}\n\nNew conversation:\n{lines}"}]
    with _lock:
        _start()
        if _idle:
            _idle.cancel()
        _idle = threading.Timer(IDLE_SECONDS, _stop)
        _idle.daemon = True
        _idle.start()
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions", method="POST",
                                     headers={"Content-Type": "application/json"},
                                     data=json.dumps({"messages": prompt, "temperature": 0.2, "max_tokens": 400}).encode())
    with urllib.request.urlopen(request, timeout=180) as reply:
        return json.loads(reply.read())["choices"][0]["message"]["content"].strip()
