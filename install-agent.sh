#!/usr/bin/env bash
# UniversaPOS AI Agent - one-line installer for Linux and macOS.
#
#   curl -fsSL <platform>/install/agent.sh | bash
#
# Asks for the username and password of your AI-only UniversaPOS account,
# downloads the agent into ~/.universapos-agent, creates a private Python
# environment, saves the sign-in to ~/.pos_agent/config.json (mode 0600) and
# starts the agent on http://127.0.0.1:8765, where you connect your database.
#
# Re-run the same command any time to update. Nothing is ever written to the
# POS database: the agent only issues read-only SELECT queries.
#
# Non-interactive use (the password then lands in your shell history, so prefer
# the prompt):
#   UNIVERSAPOS_USERNAME=owner UNIVERSAPOS_PASSWORD=secret bash install-agent.sh
set -eu -o pipefail

PLATFORM="${UNIVERSAPOS_URL:-__PLATFORM_URL__}"
USERNAME="${UNIVERSAPOS_USERNAME:-}"
PASSWORD="${UNIVERSAPOS_PASSWORD:-}"
INSTALL_DIR="${UNIVERSAPOS_AGENT_DIR:-$HOME/.universapos-agent}"
AGENT_PORT="${AGENT_PORT:-8765}"
FILES="agent.py rag.py index.html requirements.txt run.sh run.bat README.md"

say()  { printf '%s\n' "$*"; }
step() { printf '\n%s\n' "$*"; }
fail() { printf 'Error: %s\n' "$*" >&2; exit 1; }

ask() { # ask VAR "prompt" [default]
    _var=$1 _msg=$2 _def=${3:-} _val=""
    [ -n "$_def" ] && _msg="$_msg [$_def]"
    [ -r /dev/tty ] || fail "No terminal to ask on. Pass $_var as an environment variable."
    printf '%s: ' "$_msg" > /dev/tty
    IFS= read -r _val < /dev/tty || true
    [ -n "$_val" ] || _val="$_def"
    eval "$_var=\$_val"
}

ask_secret() { # ask_secret VAR "prompt"
    _var=$1 _msg=$2 _val=""
    [ -r /dev/tty ] || fail "No terminal to ask on. Pass $_var as an environment variable."
    printf '%s: ' "$_msg" > /dev/tty
    IFS= read -rs _val < /dev/tty || true
    printf '\n' > /dev/tty
    eval "$_var=\$_val"
}

say "UniversaPOS AI Agent - installer"
say "==============================="
say "Platform: $PLATFORM"

if [ -z "$PLATFORM" ] || [ "$PLATFORM" = "__PLATFORM_URL__" ]; then
    ask PLATFORM "UniversaPOS platform URL" "http://127.0.0.1:8600"
fi
PLATFORM="${PLATFORM%/}"
case "$PLATFORM" in
    http://*|https://*) ;;
    *) fail "The platform URL must start with http:// or https://" ;;
esac

[ -n "$USERNAME" ] || ask USERNAME "Username"
[ -n "$PASSWORD" ] || ask_secret PASSWORD "Password (typing is hidden)"
[ -n "$USERNAME" ] && [ -n "$PASSWORD" ] || fail "Username and password are required."

# ---------- 1. Python 3.8+ ----------
step "1. Looking for Python 3.8+ ..."
PY=""

find_python() {
    for candidate in python3 python; do
        if command -v "$candidate" >/dev/null 2>&1 \
           && "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)' 2>/dev/null; then
            PY=$(command -v "$candidate")
            return 0
        fi
    done
    return 1
}

install_python() {
    SUDO=""
    if [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1; then SUDO="sudo"; fi
    if command -v apt-get >/dev/null 2>&1; then
        $SUDO apt-get update -qq && $SUDO apt-get install -y -qq python3 python3-venv python3-pip
    elif command -v dnf >/dev/null 2>&1; then
        $SUDO dnf install -y python3 python3-pip
    elif command -v yum >/dev/null 2>&1; then
        $SUDO yum install -y python3 python3-pip
    elif command -v pacman >/dev/null 2>&1; then
        $SUDO pacman -Sy --noconfirm python python-pip
    elif command -v apk >/dev/null 2>&1; then
        $SUDO apk add --no-cache python3 py3-pip
    elif command -v brew >/dev/null 2>&1; then
        brew install python@3
    else
        return 1
    fi
}

if ! find_python; then
    say "   Not found - installing it with your package manager."
    if ! install_python >/dev/null 2>&1 || ! find_python; then
        fail "Could not install Python 3.8+. Install it from https://www.python.org/downloads/ and run this again."
    fi
fi
say "   Using $("$PY" -V 2>&1)"

# ---------- 2. sign in ----------
step "2. Signing in to UniversaPOS as $USERNAME ..."
TOKEN=$(PLATFORM="$PLATFORM" UA_USER="$USERNAME" UA_PASS="$PASSWORD" "$PY" - <<'PY'
import json, os, sys, urllib.error, urllib.request

base = os.environ["PLATFORM"].rstrip("/")
body = json.dumps({"username": os.environ["UA_USER"].strip().lower(),
                   "password": os.environ["UA_PASS"]}).encode("utf-8")
request = urllib.request.Request(base + "/api/agent/login", data=body,
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
try:
    with urllib.request.urlopen(request, timeout=40) as response:
        print(json.load(response)["token"])
except urllib.error.HTTPError as error:
    try:
        detail = json.load(error).get("detail", str(error))
    except Exception:
        detail = str(error)
    sys.stderr.write("Sign-in failed (%s): %s\n" % (error.code, detail))
    raise SystemExit(3)
except Exception as error:
    sys.stderr.write("Cannot reach %s: %s\n" % (base, error))
    raise SystemExit(4)
PY
) || fail "Sign-in failed. Check the username, the password and the platform URL."
[ -n "$TOKEN" ] || fail "Sign-in returned no token."

# ---------- 3. download ----------
step "3. Downloading the agent into $INSTALL_DIR ..."
mkdir -p "$INSTALL_DIR"

fetch() {
    _name=$1
    _dest=$2
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL --retry 2 -H "Authorization: Bearer $TOKEN" \
             "$PLATFORM/api/agent/package/$_name" -o "$_dest"
    else
        PLATFORM="$PLATFORM" TOKEN="$TOKEN" NAME="$_name" DEST="$_dest" "$PY" - <<'PY'
import os, urllib.request

url = os.environ["PLATFORM"] + "/api/agent/package/" + os.environ["NAME"]
request = urllib.request.Request(
    url, headers={"Authorization": "Bearer " + os.environ["TOKEN"]})
with urllib.request.urlopen(request, timeout=90) as response:
    with open(os.environ["DEST"], "wb") as handle:
        handle.write(response.read())
PY
    fi
}

for name in $FILES; do
    say "   $name"
    fetch "$name" "$INSTALL_DIR/$name" || fail "Could not download $name from $PLATFORM."
done
chmod +x "$INSTALL_DIR/run.sh" "$INSTALL_DIR/agent.py" 2>/dev/null || true

# ---------- 4. dependencies ----------
step "4. Installing dependencies (first run: 2-5 minutes) ..."
if [ ! -x "$INSTALL_DIR/venv/bin/python" ]; then
    "$PY" -m venv "$INSTALL_DIR/venv" \
        || fail "Could not create the Python environment (on Debian/Ubuntu install python3-venv)."
fi
"$INSTALL_DIR/venv/bin/python" -m pip install -q --upgrade pip >/dev/null 2>&1 || true
"$INSTALL_DIR/venv/bin/python" -m pip install -q -r "$INSTALL_DIR/requirements.txt" \
    || fail "Installing the agent dependencies failed."

# ---------- 5. configuration ----------
step "5. Saving your sign-in for the agent ..."
CONFIG_DIR="$HOME/.pos_agent"
mkdir -p "$CONFIG_DIR"
chmod 700 "$CONFIG_DIR" 2>/dev/null || true
CFG="$CONFIG_DIR/config.json" PLATFORM="$PLATFORM" TOKEN="$TOKEN" UA_USER="$USERNAME" \
  "$INSTALL_DIR/venv/bin/python" - <<'PY'
import json, os

path = os.environ["CFG"]
try:
    with open(path, encoding="utf-8-sig") as handle:
        data = json.load(handle)
except Exception:
    data = {}
data.update(platform_url=os.environ["PLATFORM"],
           agent_token=os.environ["TOKEN"],
           agent_username=os.environ["UA_USER"],
           ai_mode="platform")
temporary = path + ".tmp"
with open(temporary, "w", encoding="utf-8") as handle:
    json.dump(data, handle, indent=2)
os.chmod(temporary, 0o600)
os.replace(temporary, path)
PY

# ---------- 6. start ----------
step "6. Starting the agent ..."
if [ -f "$INSTALL_DIR/agent.pid" ]; then
    OLD_PID=$(cat "$INSTALL_DIR/agent.pid" 2>/dev/null || true)
    if [ -n "$OLD_PID" ]; then kill "$OLD_PID" 2>/dev/null || true; fi
    sleep 1
fi
cd "$INSTALL_DIR"
AGENT_PORT="$AGENT_PORT" nohup "$INSTALL_DIR/venv/bin/python" "$INSTALL_DIR/agent.py" \
    >> "$INSTALL_DIR/agent.log" 2>&1 &
PID=$!
printf '%s\n' "$PID" > "$INSTALL_DIR/agent.pid"
sleep 2
if ! kill -0 "$PID" 2>/dev/null; then
    tail -n 15 "$INSTALL_DIR/agent.log" >&2 2>/dev/null || true
    fail "The agent stopped on start. Is port $AGENT_PORT already in use? See $INSTALL_DIR/agent.log"
fi

AGENT_URL="http://127.0.0.1:$AGENT_PORT"
probe() {
    "$INSTALL_DIR/venv/bin/python" - "$AGENT_PORT" "$(cd "$INSTALL_DIR" && pwd -P)" >/dev/null 2>&1 <<'PY'
import json, sys, urllib.request

url = "http://127.0.0.1:%s/api/status" % sys.argv[1]
with urllib.request.urlopen(url, timeout=3) as response:
    status = json.load(response)
# Make sure the answer comes from the copy we just installed here and not from
# an older agent still holding the port.
raise SystemExit(0 if str(status.get("install_dir", "")).rstrip("/") == sys.argv[2] else 1)
PY
}

READY=0
i=0
while [ "$i" -lt 30 ]; do
    if probe; then READY=1; break; fi
    i=$((i + 1))
    sleep 1
done
[ "$READY" -eq 1 ] || fail "The agent did not answer on $AGENT_URL - see $INSTALL_DIR/agent.log"

if command -v open >/dev/null 2>&1 && [ "$(uname -s)" = "Darwin" ]; then
    open "$AGENT_URL" >/dev/null 2>&1 || true
elif [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$AGENT_URL" >/dev/null 2>&1 || true
fi

say ""
say "==========================================================="
say " Installed and signed in as $USERNAME"
say " Agent:   $AGENT_URL"
say " Files:   $INSTALL_DIR"
say " Sign-in: $CONFIG_DIR/config.json (mode 0600, stays here)"
say " Log:     $INSTALL_DIR/agent.log"
say "==========================================================="
say "Next: open $AGENT_URL, connect your POS database (read-only)"
say "      and tick only the tables the assistant may read."
say "Update later: run this same installer command again."
