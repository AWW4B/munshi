#!/usr/bin/env bash
# POS Agent 1-Click Auto-Installer for Linux & Mac
set -e

# EDIT THIS before sharing with anyone:
SERVER_URL="${SERVER_URL:-}"
if [ -z "$SERVER_URL" ]; then
    echo "ERROR: Set SERVER_URL to your central server address." >&2
    echo "Usage: SERVER_URL=https://your-ngrok-url.app ./install.sh" >&2
    exit 1
fi
INSTALL_DIR="$HOME/.pos_agent_app"
mkdir -p "$INSTALL_DIR"
cd "$INSTALL_DIR"

echo "=========================================="
echo "    POS Agent Automatic Setup (Linux/Mac) "
echo "=========================================="
echo "Server: $SERVER_URL"

# 1. Download latest agent zip and extract
echo "1. Downloading POS Agent components..."
curl -sSL -o pos-agent.zip "$SERVER_URL/api/download/pos-agent.zip"
unzip -o pos-agent.zip --strip-components=1 2>/dev/null || {
  # Fallback: download individual files
  for f in agent.py rag.py index.html requirements.txt; do
    curl -sSfL -o "$f" "$SERVER_URL/api/download/$f"
  done
}
rm -f pos-agent.zip

# 2. Write config so agent knows its central server
echo "2. Writing configuration..."
CONFIG_DIR="$HOME/.pos_agent"
mkdir -p "$CONFIG_DIR"
AGENT_TOKEN="store-$(hostname | tr ' ' '-' | tr '[:upper:]' '[:lower:]')"
cat > "$CONFIG_DIR/config.json" << CFGEOF
{"main_server_url": "$SERVER_URL", "agent_token": "$AGENT_TOKEN"}
CFGEOF
echo "   Agent token: $AGENT_TOKEN"

# 3. Ensure Python 3 — auto-install if missing
echo "3. Ensuring Python 3..."
if ! command -v python3 &>/dev/null || ! python3 -c "import sys; exit(0 if sys.version_info[:2] >= (3,8) else 1)" 2>/dev/null; then
    echo "   Python 3 not found or too old — installing..."
    if command -v apt-get &>/dev/null; then
        sudo apt-get update -qq && sudo apt-get install -y -qq python3 python3-venv python3-pip
    elif command -v yum &>/dev/null; then
        sudo yum install -y python3 python3-venv python3-pip
    elif command -v dnf &>/dev/null; then
        sudo dnf install -y python3 python3-venv python3-pip
    elif command -v brew &>/dev/null; then
        brew install python@3
    elif command -v apk &>/dev/null; then
        sudo apk add python3 python3-venv
    else
        echo "ERROR: Could not auto-install Python. Install Python 3 manually from python.org." >&2
        exit 1
    fi
fi

[ -d "venv" ] || python3 -m venv venv
./venv/bin/pip install -q --upgrade pip
./venv/bin/pip install -q -r requirements.txt

# 3b. Pre-download the ONNX embedding model (~90MB) so indexing isn't a surprise
echo "3b. Downloading local embedding model (one-time, ~90MB)..."
./venv/bin/python -c "from fastembed import TextEmbedding; TextEmbedding('sentence-transformers/all-MiniLM-L6-v2'); print('Model ready')" 2>/dev/null || true

# 4. Kill any old instance on port 8765
echo "4. Starting POS Agent..."
pkill -f "python.*agent.py" 2>/dev/null || true
sleep 1

# Start agent with central server URL passed as env var
MAIN_SERVER_URL="$SERVER_URL" AGENT_TOKEN="$AGENT_TOKEN" \
  nohup ./venv/bin/python agent.py > agent.log 2>&1 &
AGENT_PID=$!
echo "   Agent started (PID $AGENT_PID)"

# 5. Wait for agent to be ready
echo "5. Waiting for agent to be ready..."
for i in $(seq 1 15); do
    sleep 1
    if curl -sf http://127.0.0.1:8765/api/status > /dev/null 2>&1; then
        echo "   Agent is up!"
        break
    fi
    echo "   Waiting... ($i/15)"
done

# 6. Auto-trigger connect (scan for POS DB)
echo "6. Auto-scanning for your POS database..."
curl -sf -X POST http://127.0.0.1:8765/api/connect \
     -H "Content-Type: application/json" \
     -d '{}' > /dev/null 2>&1 || true

# 7. Wait for scan and auto-index safe tables
# Note: first run also downloads the ONNX embedding model (~90MB from HuggingFace),
# so allow up to 5 minutes for the whole indexing process.
echo "7. Auto-indexing (first run downloads a model, may take a few minutes)..."
sleep 5
for i in $(seq 1 150); do
    STATUS=$(curl -sf http://127.0.0.1:8765/api/status 2>/dev/null || echo '{}')
    NEED_TABLES=$(echo "$STATUS" | python3 -c "import json,sys; s=json.load(sys.stdin); print(s.get('need_tables','false'))" 2>/dev/null || echo "false")
    READY=$(echo "$STATUS" | python3 -c "import json,sys; s=json.load(sys.stdin); print(s.get('ready','false'))" 2>/dev/null || echo "false")

    if [ "$READY" = "True" ] || [ "$READY" = "true" ]; then
        echo "   Ready!"
        break
    fi

    if [ "$NEED_TABLES" = "True" ] || [ "$NEED_TABLES" = "true" ]; then
        echo "   Database found! Auto-selecting safe tables..."
        # Pick all tables that don't match sensitive name patterns
        TABLES=$(echo "$STATUS" | python3 -c "
import json, sys, re
s = json.load(sys.stdin)
bad = re.compile(r'log|audit|session|user|password|token|migration|sqlite_', re.I)
tables = [t['name'] for t in s.get('tables', []) if not bad.search(t['name'])]
print(json.dumps(tables))
" 2>/dev/null || echo '[]')
        if [ "$TABLES" != "[]" ] && [ -n "$TABLES" ]; then
            curl -sf -X POST http://127.0.0.1:8765/api/index \
                 -H "Content-Type: application/json" \
                 -d "{\"tables\": $TABLES}" > /dev/null 2>&1 || true
            echo "   Building knowledge index..."
        fi
    fi
    sleep 2
done

# 8. Open browser with autoconnect flag
echo "8. Opening POS Assistant in browser..."
xdg-open "http://127.0.0.1:8765?autoconnect=1" 2>/dev/null \
  || open "http://127.0.0.1:8765?autoconnect=1" 2>/dev/null \
  || true

echo ""
echo "=========================================="
echo " POS Assistant is running!"
echo " Open: http://127.0.0.1:8765"
echo " Logs: $INSTALL_DIR/agent.log"
echo "=========================================="
