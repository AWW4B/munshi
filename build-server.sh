#!/usr/bin/env bash
# Builds the Shop PC server the desktop installer ships (dist-server/shop-server/).
set -euo pipefail
cd "$(dirname "$0")"
# A release is not built while the assistant's map of the app is out of date.
PYTHONIOENCODING=utf-8 .venv/Scripts/python -m app.check_map
.venv/Scripts/python -m PyInstaller --noconfirm --clean --onedir --name shop-server \
  --distpath dist-server --workpath build-server --specpath build-server \
  --paths . --paths ../pos-ai \
  --collect-submodules app --collect-submodules pos_ai --collect-submodules uvicorn \
  --add-data "$(pwd -W)/../pos-ai/urdu_glossary.json;." \
  --add-data "$(pwd -W)/app/mobile;app/mobile" \
  --collect-submodules websockets --collect-submodules segno --collect-all sherpa_onnx \
  --exclude-module pytest --exclude-module tkinter \
  --log-level WARN shop_server.py
