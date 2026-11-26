#!/usr/bin/env bash
# Builds the Shop PC server the desktop installer ships (dist-server/shop-server/).
set -euo pipefail
cd "$(dirname "$0")"
.venv/Scripts/python -m PyInstaller --noconfirm --clean --onedir --name shop-server \
  --distpath dist-server --workpath build-server --specpath build-server \
  --paths . --paths ../pos-ai \
  --collect-submodules app --collect-submodules pos_ai --collect-submodules uvicorn \
  --add-data "$(pwd -W)/../pos-ai/urdu_glossary.json;." \
  --add-data "$(pwd -W)/app/mobile;app/mobile" \
  --collect-submodules websockets --collect-submodules segno \
  --exclude-module pytest --exclude-module tkinter \
  --log-level WARN shop_server.py
