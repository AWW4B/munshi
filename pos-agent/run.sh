#!/usr/bin/env bash
cd "$(dirname "$0")"
[ -d venv ] || python3 -m venv venv
source venv/bin/activate
pip install -q -r requirements.txt
[ -z "$OPENAI_API_KEY" ] && echo "Tip: sign in to UniversaPOS in the UI (recommended) or export OPENAI_API_KEY for local AI"
python agent.py
