#!/usr/bin/env bash
# AE EA - single repo runner (run.sh) - bot is the relay
#
# Bot relay: outbound pushes via sendMessage + inbound via getUpdates polling.
# No webhook, no inbound port. Dashboard + bot share one control handler:
#   main.py:_execute_control(action, params, source, engine)
# This relay is IMPLEMENTED (not aspirational): main.py polls getUpdates in a
# daemon thread, gates to the bound TELEGRAM_CHAT_ID, and replies in-chat.
# Execution is SIMULATED (no broker).
#
# Credential rule (user-specified):
#   - TELEGRAM_BOT_TOKEN: NEVER saved. Prompted every session restart,
#     exported in memory for that run only, never written to .env / disk.
#   - EVERYTHING ELSE: exported and saved to .env, loaded from .env next run.
#     That is: TELEGRAM_CHAT_ID, SYMBOL, UPDATE_INTERVAL, ENABLE_DASHBOARD,
#     DASHBOARD_PORT, ENABLE_DASHBOARD_CONTROLS, DASHBOARD_TOKEN,
#     plus any PUSH_* vars already in the environment.
#
# .env is gitignored (see .gitignore) and written with mode 600.
# If .env ever contains a TELEGRAM_BOT_TOKEN line (e.g. from an old run),
# it is stripped on load and never written back.
#
# This script runs main.py in the FOREGROUND with `exec`, so Ctrl+C stops
# the engine and all engine output goes straight to this console.
#
# Startup note (main.py history replay): on start, main.py seeds the last
# 200 bars and *determines* state from them by replaying every bar through
# the real tick path. That replay can take ~30s on first start and on
# /reset / /symbol / /start_feed. It is not a hang: no orders, toasts, or
# pushes are emitted during replay. Do not Ctrl+C during it unless you
# mean to stop the engine.
#
# Usage:
#   bash run.sh              # normal run: prompts for token every restart
#   bash run.sh --help       # usage, no prompts, no .env write
#   bash run.sh --check      # compile main.py + dashboard.py, validate
#                            # config, report, exit 0. No prompts, no
#                            # .env write, engine is NOT started.
set -euo pipefail
cd "$(dirname "$0")"

# --- 0. CLI args (before any prompt or .env write) ---
_CHECK_ONLY=0
if [ "${1:-}" = "--help" ] || [ "${1:-}" = "-h" ] || [ "${1:-}" = "help" ]; then
  cat >&2 <<'EOF'
Usage: bash run.sh [--help] [--check]
  (no args)   Start the engine in the foreground. Prompts for
              TELEGRAM_BOT_TOKEN every restart (never saved).
              TELEGRAM_CHAT_ID and every other var are saved to .env.
  --help      Show this usage. No prompts, no .env write.
  --check     Compile main.py + dashboard.py, validate config,
              report, exit 0. No prompts, no .env write, no engine.
Env overrides (shell-exported vars win over .env, and are saved back):
  TELEGRAM_CHAT_ID SYMBOL UPDATE_INTERVAL ENABLE_DASHBOARD
  DASHBOARD_PORT ENABLE_DASHBOARD_CONTROLS DASHBOARD_TOKEN
  PUSH_ON_SIGNAL PUSH_ON_EXECUTION PUSH_ON_FVG PUSH_ON_CLOSE
  PUSH_DEDUP_WINDOW_MS
EOF
  exit 0
fi
if [ "${1:-}" = "--check" ] || [ "${1:-}" = "--dry-run" ]; then
  _CHECK_ONLY=1
fi
if [ $# -gt 1 ]; then
  echo "run.sh takes at most one argument: --help or --check" >&2
  exit 2
fi
if [ $# -eq 1 ] && [ "$_CHECK_ONLY" = "0" ]; then
  echo "Unknown argument: $1 (use --help or --check)" >&2
  exit 2
fi

# --- Helpers ---
# Strip any token line from a file (never let the token persist).
_strip_token_line() {
  # $1 = file. Removes lines starting with TELEGRAM_BOT_TOKEN= (with optional export).
  local f="$1"
  if [ -f "$f" ]; then
    grep -v -E '^(export[[:space:]]+)?TELEGRAM_BOT_TOKEN=' "$f" > "$f.tmp" || true
    mv "$f.tmp" "$f"
  fi
}

# --- 1. Load .env if present (token stripped first) ---
# Shell-exported vars win over .env: if you run
#   SYMBOL=ETH-USD bash run.sh
# that value is used for this run AND saved back to .env below.
# .env only fills in vars the shell did not already export.
_shell_vars=()
for _v in TELEGRAM_CHAT_ID SYMBOL UPDATE_INTERVAL ENABLE_DASHBOARD DASHBOARD_PORT ENABLE_DASHBOARD_CONTROLS DASHBOARD_TOKEN PUSH_ON_SIGNAL PUSH_ON_EXECUTION PUSH_ON_FVG PUSH_ON_CLOSE PUSH_DEDUP_WINDOW_MS; do
  if [ -n "${!_v+x}" ]; then
    _shell_vars+=("$_v")
    printf -v "_SHELL_SAVED_$_v" '%s' "${!_v}"
  fi
done
if [ -f .env ]; then
  _strip_token_line .env
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi
# Restore shell-exported values (they take precedence over .env).
for _v in "${_shell_vars[@]}"; do
  _tmp="_SHELL_SAVED_$_v"
  printf -v "$_v" '%s' "${!_tmp}"
  unset "$_tmp"
done
unset _shell_vars _tmp _v

# --- 2. Defaults for every non-token var (only when still empty) ---
: "${TELEGRAM_CHAT_ID:=}"
: "${SYMBOL:=BTC-USD}"
: "${UPDATE_INTERVAL:=30}"
: "${ENABLE_DASHBOARD:=1}"
: "${DASHBOARD_PORT:=8080}"
: "${ENABLE_DASHBOARD_CONTROLS:=0}"
: "${DASHBOARD_TOKEN:=}"
# PUSH_* keep whatever main.py defaults to when unset; do not force them here.

# --- 2b. Validate config (fail fast with a clear message, not a silent main.py crash) ---
if ! [[ "${UPDATE_INTERVAL}" =~ ^[0-9]+$ ]] || [ "${UPDATE_INTERVAL}" -lt 1 ]; then
  echo "UPDATE_INTERVAL must be a positive integer, got: ${UPDATE_INTERVAL}" >&2; exit 2
fi
if ! [[ "${DASHBOARD_PORT}" =~ ^[0-9]+$ ]] || [ "${DASHBOARD_PORT}" -lt 1 ] || [ "${DASHBOARD_PORT}" -gt 65535 ]; then
  echo "DASHBOARD_PORT must be 1-65535, got: ${DASHBOARD_PORT}" >&2; exit 2
fi
for _v in ENABLE_DASHBOARD ENABLE_DASHBOARD_CONTROLS; do
  if [ "${!_v}" != "0" ] && [ "${!_v}" != "1" ]; then
    echo "$_v must be 0 or 1, got: ${!_v}" >&2; exit 2
  fi
done
unset _v

# --- 2c. --check: compile + preflight, then exit before any prompt or .env write ---
if [ "$_CHECK_ONLY" = "1" ]; then
  if ! command -v python3 >/dev/null 2>&1; then echo "python3 not found on PATH." >&2; exit 2; fi
  if [ ! -f main.py ]; then echo "main.py not found in $(pwd)." >&2; exit 2; fi
  if [ "${ENABLE_DASHBOARD:-0}" = "1" ] && [ ! -f dashboard.py ]; then echo "ENABLE_DASHBOARD=1 but dashboard.py not found in $(pwd)." >&2; exit 2; fi
  python3 -m py_compile main.py || exit 2
  if [ -f dashboard.py ]; then python3 -m py_compile dashboard.py || exit 2; fi
  echo "check OK: main.py + dashboard.py compile." >&2
  echo "check OK: SYMBOL=${SYMBOL} UPDATE_INTERVAL=${UPDATE_INTERVAL} ENABLE_DASHBOARD=${ENABLE_DASHBOARD} DASHBOARD_PORT=${DASHBOARD_PORT} ENABLE_DASHBOARD_CONTROLS=${ENABLE_DASHBOARD_CONTROLS}" >&2
  if [ -n "${TELEGRAM_CHAT_ID:-}" ]; then echo "check OK: TELEGRAM_CHAT_ID is set (value not shown)." >&2; else echo "check note: TELEGRAM_CHAT_ID is empty - a normal run would prompt for it once and save it to .env." >&2; fi
  echo "check OK: TELEGRAM_BOT_TOKEN is never read from .env and never written to .env." >&2
  exit 0
fi

# --- 3. Prompt for TELEGRAM_CHAT_ID once, then save it ---
# Chat is persisted, so this prompt only fires on the very first run
# (or when .env / env has no chat id). Token is NOT prompted here.
if [ -z "${TELEGRAM_CHAT_ID:-}" ]; then
  printf 'Enter TELEGRAM_CHAT_ID (saved to .env, asked once): ' >&2
  if ! IFS= read -r TELEGRAM_CHAT_ID; then
    echo "TELEGRAM_CHAT_ID is required." >&2
    exit 2
  fi
  TELEGRAM_CHAT_ID="$(printf '%s' "$TELEGRAM_CHAT_ID" | tr -d '[:space:]')"
  if [ -z "$TELEGRAM_CHAT_ID" ]; then
    echo "TELEGRAM_CHAT_ID is required." >&2
    exit 2
  fi
fi

# --- 4. DASHBOARD_TOKEN: only needed when controls are on ---
# It is a non-bot-token var, so per your rule it IS saved to .env.
# Prompted (hidden) only when controls are on and it is still empty.
if [ "${ENABLE_DASHBOARD_CONTROLS:-0}" = "1" ] && [ -z "${DASHBOARD_TOKEN:-}" ]; then
  printf 'Enter DASHBOARD_TOKEN (hidden, saved to .env): ' >&2
  if ! IFS= read -r -s DASHBOARD_TOKEN; then
    echo "DASHBOARD_TOKEN is required when ENABLE_DASHBOARD_CONTROLS=1." >&2
    exit 2
  fi
  echo "" >&2
fi

# --- 5. Save every non-token var back to .env (exported + saved) ---
# Writes atomically (.env.tmp -> .env), mode 600, never includes the token.
{
  printf 'TELEGRAM_CHAT_ID=%q\n' "$TELEGRAM_CHAT_ID"
  printf 'SYMBOL=%q\n' "$SYMBOL"
  printf 'UPDATE_INTERVAL=%q\n' "$UPDATE_INTERVAL"
  printf 'ENABLE_DASHBOARD=%q\n' "$ENABLE_DASHBOARD"
  printf 'DASHBOARD_PORT=%q\n' "$DASHBOARD_PORT"
  printf 'ENABLE_DASHBOARD_CONTROLS=%q\n' "$ENABLE_DASHBOARD_CONTROLS"
  printf 'DASHBOARD_TOKEN=%q\n' "$DASHBOARD_TOKEN"
  # Preserve any PUSH_* vars that were in the environment, if set.
  for _v in PUSH_ON_SIGNAL PUSH_ON_EXECUTION PUSH_ON_FVG PUSH_ON_CLOSE PUSH_DEDUP_WINDOW_MS; do
    if [ -n "${!_v:-}" ]; then
      printf '%s=%q\n' "$_v" "${!_v}"
    fi
  done
} > .env.tmp
mv .env.tmp .env
chmod 600 .env

# --- 6. Export every non-token var for main.py (this run) ---
export TELEGRAM_CHAT_ID SYMBOL UPDATE_INTERVAL ENABLE_DASHBOARD DASHBOARD_PORT ENABLE_DASHBOARD_CONTROLS DASHBOARD_TOKEN

# FIX (audit): make dashboard ON/OFF visible before token prompt, so off-by-default
# is not silent. .env pins ENABLE_DASHBOARD=0 after first run; this line shows it.
if [ "${ENABLE_DASHBOARD:-0}" = "1" ]; then
  echo "Dashboard: ENABLED - after start, use Web Preview -> Preview on port ${DASHBOARD_PORT} (must match DASHBOARD_PORT)." >&2
  if [ -n "${WEB_HOST:-}" ]; then
    echo "Dashboard: preview URL will be https://${DASHBOARD_PORT}-${WEB_HOST} | local http://127.0.0.1:${DASHBOARD_PORT}" >&2
  else
    echo "Dashboard: WEB_HOST is empty (not in Cloud Shell?) - preview URL will fall back to http://127.0.0.1:${DASHBOARD_PORT}" >&2
  fi
else
  echo "Dashboard: OFF (ENABLE_DASHBOARD=0) - run with ENABLE_DASHBOARD=1 to enable, e.g. ENABLE_DASHBOARD=1 bash run.sh" >&2
fi
for _v in PUSH_ON_SIGNAL PUSH_ON_EXECUTION PUSH_ON_FVG PUSH_ON_CLOSE PUSH_DEDUP_WINDOW_MS; do
  if [ -n "${!_v:-}" ]; then export "$_v"; fi
done

# --- 7. Prompt for TELEGRAM_BOT_TOKEN EVERY session restart ---
# Never read from .env (it is stripped above), never written to .env.
# If the token is already exported in THIS shell (e.g. CI / already-exported
# for this session), reuse it for this run only. A fresh shell has no token,
# so it prompts. That is the "prompt per session restart" behaviour.
if [ -z "${TELEGRAM_BOT_TOKEN:-}" ]; then
  printf 'Enter TELEGRAM_BOT_TOKEN (hidden, NOT saved, this session only): ' >&2
  if ! IFS= read -r -s TELEGRAM_BOT_TOKEN; then
    echo "TELEGRAM_BOT_TOKEN is required." >&2
    exit 2
  fi
  echo "" >&2
  TELEGRAM_BOT_TOKEN="$(printf '%s' "$TELEGRAM_BOT_TOKEN" | tr -d '[:space:]')"
  if [ -z "$TELEGRAM_BOT_TOKEN" ]; then
    echo "TELEGRAM_BOT_TOKEN is required." >&2
    exit 2
  fi
fi
export TELEGRAM_BOT_TOKEN

# --- 8. Preflight, then run ---
if ! command -v python3 >/dev/null 2>&1; then echo "python3 not found on PATH." >&2; exit 2; fi
if [ ! -f main.py ]; then echo "main.py not found in $(pwd) - run this script from the repo directory." >&2; exit 2; fi
if [ "${ENABLE_DASHBOARD:-0}" = "1" ] && [ ! -f dashboard.py ]; then echo "ENABLE_DASHBOARD=1 but dashboard.py not found in $(pwd)." >&2; exit 2; fi
if [ "${ENABLE_DASHBOARD:-0}" = "1" ]; then
  if ! python3 -c "import socket; s=socket.socket(); s.bind(('127.0.0.1', ${DASHBOARD_PORT})); s.close()" 2>/dev/null; then
    echo "Warning: port ${DASHBOARD_PORT} looks already in use - the dashboard may fail to bind. Stop the other process or set DASHBOARD_PORT." >&2
  fi
fi
echo "Starting AE EA: SYMBOL=${SYMBOL} UPDATE_INTERVAL=${UPDATE_INTERVAL}s dashboard=${ENABLE_DASHBOARD} port=${DASHBOARD_PORT} controls=${ENABLE_DASHBOARD_CONTROLS}" >&2
echo "Startup seeds 200 bars and determines state via history replay (can take ~30s; no orders/toasts during replay)." >&2
# main.py prints the dashboard link first when ENABLE_DASHBOARD=1.
exec python3 main.py

# Relay check: main.py starts _ensure_bot_polling(engine) after OnInit.
# If you see 'Bot relay polling started' in the log, inbound commands work.
