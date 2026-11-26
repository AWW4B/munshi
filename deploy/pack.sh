#!/usr/bin/env bash
# Run on the PC (Git Bash) after `npm run build` in universapos/frontend.
# Writes deploy/universapos.tar.gz: server code, AI engine, agent, built website.
set -euo pipefail
cd "$(dirname "$0")/.."
test -f universapos/frontend/dist/index.html || { echo "Build the website first."; exit 1; }
{
  git ls-files -co --exclude-standard -- universapos/app universapos/run.py universapos/requirements.txt pos-ai pos-agent cloud deploy
  find universapos/frontend/dist -type f
} | grep -vE '(^|/)\.claude/|(^|/)\.env$|\.tar\.gz$' > deploy/files.txt
tar -czf deploy/universapos.tar.gz -T deploy/files.txt
rm deploy/files.txt
ls -lh deploy/universapos.tar.gz
