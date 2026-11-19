#!/usr/bin/env bash
# Munshi cloud: install a deploy bundle on the VM, and put the old version back if the new one does not come up.
#
#     bash install.sh
#
# Run it from the folder the bundle was unzipped into. It is safe to run again: every step either checks first or
# can be repeated, and a rollback point is saved each time. In order:
#
#   1. verify the checksums of the wheels in this bundle           (nothing is changed if they do not match)
#   2. save what is installed now as a rollback point             (a pip freeze line and a copy of the installed packages)
#   3. pip install --force-reinstall --no-deps into the venv
#   4. db-migrate for the Logs database and/or the Core database, only where this bundle ships a migration file the
#      installed version does not have (see MANIFEST.txt). It prompts for the Oracle ADMIN password, once per database:
#      run this in an interactive ssh session (plain `ssh`, not `ssh host command`). The password is read by db-migrate
#      itself, never by this script, and is not stored. db-migrate also re-grants the application user its rights.
#   5. restart the service
#   6. wait up to 60 s for /healthz
#   7. run `munshi_cloud doctor`
#
# If step 3, 4, 5, 6 or 7 fails, the saved packages are put back, the service is restarted on them, and this script
# exits non-zero saying what failed. Database migrations are not undone: they only ever add tables and columns, and the
# previous version of the code ignores what it does not know about.
#
# What it never does: read or print a secret, write anything under /etc/munshi, or touch the wallets. The migrations and
# the doctor read /etc/munshi/munshi.env through sudo, as deploy/README.md does.
#
# Settings (all optional; the defaults are the production VM; the test-suite sets them to run against a stand-in):
#   MUNSHI_HOME=/opt/munshi          the install root (the venv is $MUNSHI_HOME/venv, rollback points go in $MUNSHI_HOME/rollback)
#   MUNSHI_SERVICE=munshi            the systemd unit
#   MUNSHI_ENV_FILE=/etc/munshi/munshi.env
#   MUNSHI_HEALTH_URL=http://127.0.0.1:8080/healthz
#   MUNSHI_HEALTH_TIMEOUT=60         seconds to wait for /healthz
#   MUNSHI_KEEP_ROLLBACKS=5          rollback points kept
#   MUNSHI_MIGRATE=auto              auto: only targets with a new migration file; all: both databases, always
#   MUNSHI_NO_TTY_CHECK=1            skip the 'is this a terminal' check (the test-suite replaces db-migrate with a stand-in)

set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MUNSHI_HOME="${MUNSHI_HOME:-/opt/munshi}"
VENV="${MUNSHI_VENV:-$MUNSHI_HOME/venv}"
PY="$VENV/bin/python"
SERVICE="${MUNSHI_SERVICE:-munshi}"
ENV_FILE="${MUNSHI_ENV_FILE:-/etc/munshi/munshi.env}"
HEALTH_URL="${MUNSHI_HEALTH_URL:-http://127.0.0.1:8080/healthz}"
HEALTH_TIMEOUT="${MUNSHI_HEALTH_TIMEOUT:-60}"
POLL_EVERY="${MUNSHI_POLL_INTERVAL:-2}"
KEEP="${MUNSHI_KEEP_ROLLBACKS:-5}"
MIGRATE_MODE="${MUNSHI_MIGRATE:-auto}"
ROLLBACKS="$MUNSHI_HOME/rollback"
PACKAGES=(munshi_cloud munshi_protocol)         # import names; also the names of the dist-info folders

if [ "$(id -u)" -eq 0 ]; then SUDO=(); else SUDO=(sudo); fi

say()  { printf '[install] %s\n' "$*"; }
warn() { printf '[install] WARNING: %s\n' "$*" >&2; }
die()  { printf '\n[install] FAILED: %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- helpers

purelib() { "$PY" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])'; }

# Run a munshi_cloud command with the server's settings loaded. The settings file is readable by root only, so the
# source happens inside a root shell; the values never reach this script's own environment or output.
run_munshi() {
    "${SUDO[@]}" bash -c 'set -a; . "$1"; set +a; cd "$2"; shift 2; exec "$@"' _ "$ENV_FILE" "$MUNSHI_HOME" "$PY" -m munshi_cloud "$@"
}

restart_service() { "${SUDO[@]}" systemctl restart "$SERVICE"; }

wait_healthy() {
    local deadline=$((SECONDS + HEALTH_TIMEOUT)) body
    while :; do
        body="$(curl -fsS --max-time 3 "$HEALTH_URL" 2>/dev/null)" && case "$body" in *'"status"'*'"ok"'*) return 0 ;; esac
        [ "$SECONDS" -ge "$deadline" ] && return 1
        sleep "$POLL_EVERY"
    done
}


# Which databases need a migration? The bundle's MANIFEST.txt lists the migration files it ships ("sql logs: 001_x.sql 002_y.sql").
# A database needs one when a listed file is not in the version installed now: the files are numbered and db-migrate applies by
# number, so a file the old code never had cannot have been applied by it. Nothing is asked of the database.
migration_needed() {
    local target="$1" listed file lib
    [ "$MIGRATE_MODE" = "all" ] && return 0
    listed="$(sed -n "s/^sql $target: //p" "$HERE/MANIFEST.txt" 2>/dev/null)"
    [ -n "$listed" ] || return 0                       # no list in the manifest: migrate, to be safe
    lib="$(purelib)" || return 0
    for file in $listed; do
        [ -e "$lib/munshi_cloud/sql/$target/$file" ] || return 0
    done
    return 1
}

# Decided once, BEFORE the install, while the old version is still on disk to compare with.
NEED_LOGS=0; NEED_CORE=0
decide_migrations() {
    migration_needed logs && NEED_LOGS=1
    migration_needed core && NEED_CORE=1
    return 0
}
needs_migration() { [ "$([ "$1" = logs ] && echo "$NEED_LOGS" || echo "$NEED_CORE")" = 1 ]; }

# db-migrate asks for the ADMIN password on the terminal, so it cannot run from a pipe or a non-interactive ssh command.
require_terminal_if_migrating() {
    [ "${MUNSHI_NO_TTY_CHECK:-}" = "1" ] && return 0
    [ "$NEED_LOGS$NEED_CORE" = "00" ] && return 0
    [ -t 0 ] && [ -t 1 ] || die "this install runs a database migration, and db-migrate asks for the Oracle ADMIN password on the terminal. Run install.sh in an interactive ssh session ('ssh -i <key> ubuntu@<ip>', then 'bash install.sh'). Nothing was changed."
}

# ---------------------------------------------------------------- 1. checksums

verify_checksums() {
    [ -f "$HERE/SHA256SUMS" ] || die "SHA256SUMS is missing from the bundle. Unzip it again from the original file."
    ( cd "$HERE" && sha256sum --check --strict SHA256SUMS ) || die "a file in this bundle does not match SHA256SUMS. Nothing was installed. Copy the zip over again."
    shopt -s nullglob
    WHEELS=("$HERE"/wheels/*.whl)
    shopt -u nullglob
    [ "${#WHEELS[@]}" -ge 2 ] || die "expected the munshi_cloud and munshi_protocol wheels in $HERE/wheels."
}

# ---------------------------------------------------------------- 2. rollback point

ROLLBACK_DIR=""
save_rollback_point() {
    local lib stamp
    lib="$(purelib)" || die "could not ask $PY where its packages live. Is $VENV the right venv?"
    stamp="$(date +%Y%m%d-%H%M%S)"
    ROLLBACK_DIR="$ROLLBACKS/$stamp"
    mkdir -p "$ROLLBACK_DIR/site" || die "could not create $ROLLBACK_DIR."
    # The freeze line: what pip believes is installed, for the record and for a human to read.
    "$PY" -m pip freeze 2>/dev/null | grep -iE '^(munshi[-_](cloud|protocol))\b' > "$ROLLBACK_DIR/freeze.txt" || true
    local saved=0 item
    for name in "${PACKAGES[@]}"; do
        for item in "$lib/$name" "$lib/$name"-*.dist-info "$lib/$name"-*.egg-info; do
            [ -e "$item" ] || continue
            cp -a "$item" "$ROLLBACK_DIR/site/" || die "could not copy $item into the rollback point."
            saved=$((saved + 1))
        done
    done
    printf '%s\n' "$lib" > "$ROLLBACK_DIR/purelib.txt"
    if [ "$saved" -eq 0 ]; then
        : > "$ROLLBACK_DIR/EMPTY"
        say "nothing was installed yet, so there is nothing to roll back to (first install)."
    else
        say "rollback point saved: $ROLLBACK_DIR ($(tr '\n' ' ' < "$ROLLBACK_DIR/freeze.txt"))"
    fi
    # Keep the newest few.
    ls -1d "$ROLLBACKS"/*/ 2>/dev/null | sort | head -n "-$KEEP" | while read -r old; do rm -rf "$old"; done
}

restore_rollback_point() {
    [ -n "$ROLLBACK_DIR" ] || return 1
    if [ -e "$ROLLBACK_DIR/EMPTY" ]; then
        warn "this was the first install; there is no earlier version to put back. The service may be down: see 'journalctl -u $SERVICE'."
        return 1
    fi
    local lib; lib="$(cat "$ROLLBACK_DIR/purelib.txt")"
    local name item
    for name in "${PACKAGES[@]}"; do
        rm -rf "$lib/$name" "$lib/$name"-*.dist-info "$lib/$name"-*.egg-info
    done
    for item in "$ROLLBACK_DIR"/site/*; do
        [ -e "$item" ] || continue
        cp -a "$item" "$lib/" || return 1
    done
}

# ---------------------------------------------------------------- 3-7. the deploy

STEP=""
deploy() {
    STEP="pip install"
    say "installing the new version into $VENV"
    "$PY" -m pip install --force-reinstall --no-deps --no-index --disable-pip-version-check "${WHEELS[@]}" || return 1

    local target
    for target in logs core; do
        STEP="db-migrate ($target)"
        if needs_migration "$target"; then
            say "applying $target database migrations: you will be asked for the Oracle ADMIN password"
            run_munshi db-migrate --target "$target" || return 1
        else
            say "no new $target migration in this bundle; skipping db-migrate --target $target"
        fi
    done

    STEP="service restart"
    say "restarting $SERVICE"
    restart_service || return 1

    STEP="healthz"
    say "waiting up to ${HEALTH_TIMEOUT}s for $HEALTH_URL"
    wait_healthy || return 1

    STEP="doctor"
    say "running doctor"
    run_munshi doctor || return 1
    return 0
}

roll_back() {
    say "rolling back to the version saved before this install"
    if ! restore_rollback_point; then
        die "$STEP failed, and the previous version could not be restored. Look at 'journalctl -u $SERVICE -n 100'."
    fi
    restart_service || warn "could not restart $SERVICE after the rollback."
    if wait_healthy; then
        printf '\n[install] FAILED at "%s". The previous version has been put back and is answering /healthz.\n' "$STEP" >&2
        printf '[install] Nothing new is running. Look at: journalctl -u %s -n 100 --no-pager\n' "$SERVICE" >&2
    else
        printf '\n[install] FAILED at "%s", and the previous version is NOT answering /healthz after the rollback either.\n' "$STEP" >&2
        printf '[install] Look at: journalctl -u %s -n 100 --no-pager\n' "$SERVICE" >&2
    fi
    exit 1
}

main() {
    [ -x "$PY" ] || die "$PY not found. This is meant to run on the VM, where the venv is $VENV (override with MUNSHI_HOME)."
    command -v curl >/dev/null || die "curl is not installed."
    command -v sha256sum >/dev/null || die "sha256sum is not installed."
    if command -v flock >/dev/null; then
        mkdir -p "$MUNSHI_HOME" && exec 9>"$MUNSHI_HOME/.install.lock" && { flock -n 9 || die "another install is running."; }
    fi
    [ -f "$HERE/MANIFEST.txt" ] && say "bundle: $(tr '\n' ' ' < "$HERE/MANIFEST.txt")"
    verify_checksums
    decide_migrations
    require_terminal_if_migrating
    save_rollback_point
    if deploy; then
        printf '\n[install] OK: the new version is running, healthy, and doctor passes. Rollback point kept at %s\n' "$ROLLBACK_DIR"
        exit 0
    fi
    roll_back
}

main "$@"
