"""The Shop PC server: what the desktop app starts. Shop data never leaves this machine.

Environment (set by the app): POS_DATA_DIR (required), POS_PORT. The process exits
when its standard input closes, so it never outlives the app, even after a crash.
"""
import os
import secrets
import sys
import threading
from pathlib import Path


def _exit_with_parent():
    try:
        while sys.stdin.buffer.read(1024):
            pass
    finally:
        os._exit(0)


def main():
    data = Path(os.environ["POS_DATA_DIR"])
    data.mkdir(parents=True, exist_ok=True)
    os.environ["POS_LOCAL"] = "1"
    os.environ.setdefault("POS_AI_ANALYTICS", str(data / "ai_analytics.jsonl"))
    # The seeded platform account is never used on a shop computer: give it a password
    # nobody knows, which also keeps a generated one out of the log.
    os.environ.setdefault("POS_INITIAL_ADMIN_PASSWORD", secrets.token_urlsafe(32))

    log = data / "server.log"
    if log.is_file() and log.stat().st_size > 2_000_000:
        os.replace(log, data / "server.old.log")
    sys.stdout = sys.stderr = open(log, "a", encoding="utf-8", buffering=1)
    threading.Thread(target=_exit_with_parent, daemon=True).start()

    if not getattr(sys, "frozen", False):  # running from source
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pos-ai"))
    import uvicorn
    from app.main import app

    # No access log: request paths and search terms are shop data.
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("POS_PORT", "8600")), server_header=False,
                access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
