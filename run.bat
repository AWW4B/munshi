@echo off
if not exist venv python -m venv venv
call venv\Scripts\activate
pip install -q -r requirements.txt
if "%OPENAI_API_KEY%"=="" echo Tip: sign in to UniversaPOS in the UI (recommended) or set OPENAI_API_KEY for local AI
start http://127.0.0.1:8765
python agent.py
