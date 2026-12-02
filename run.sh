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
set -euo pipefail
cd "$(dirname "$0")"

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
_shell_saved=""
for _v in TELEGRAM_CHAT_ID SYMBOL UPDATE_INTERVAL ENABLE_DASHBOARD DASHBOARD_PORT ENABLE_DASHBOARD_CONTROLS DASHBOARD_TOKEN PUSH_ON_SIGNAL PUSH_ON_EXECUTION PUSH_ON_FVG PUSH_ON_CLOSE PUSH_DEDUP_WINDOW_MS; do
  if [ -n "${!_v+x}" ]; then
    _shell_saved="$_shell_saved $_v=${!_v}"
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
for _pair in $_shell_saved; do
  _k="${_pair%%=*}"; _val="${_pair#*=}"
  printf -v "$_k" '%s' "$_val"
done
unset _shell_saved _pair _k _val _v

# --- 2. Defaults for every non-token var (only when still empty) ---
: "${TELEGRAM_CHAT_ID:=}"
: "${SYMBOL:=BTC-USD}"
: "${UPDATE_INTERVAL:=30}"
: "${ENABLE_DASHBOARD:=1}"
: "${DASHBOARD_PORT:=8080}"
: "${ENABLE_DASHBOARD_CONTROLS:=0}"
: "${DASHBOARD_TOKEN:=}"
# PUSH_* keep whatever main.py defaults to when unset; do not force them here.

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
  printf 'TELEGRAM_CHAT_ID=%s\n' "$TELEGRAM_CHAT_ID"
  printf 'SYMBOL=%s\n' "$SYMBOL"
  printf 'UPDATE_INTERVAL=%s\n' "$UPDATE_INTERVAL"
  printf 'ENABLE_DASHBOARD=%s\n' "$ENABLE_DASHBOARD"
  printf 'DASHBOARD_PORT=%s\n' "$DASHBOARD_PORT"
  printf 'ENABLE_DASHBOARD_CONTROLS=%s\n' "$ENABLE_DASHBOARD_CONTROLS"
  printf 'DASHBOARD_TOKEN=%s\n' "$DASHBOARD_TOKEN"
  # Preserve any PUSH_* vars that were in the environment, if set.
  for _v in PUSH_ON_SIGNAL PUSH_ON_EXECUTION PUSH_ON_FVG PUSH_ON_CLOSE PUSH_DEDUP_WINDOW_MS; do
    if [ -n "${!_v:-}" ]; then
      printf '%s=%s\n' "$_v" "${!_v}"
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

# --- 8. Run ---
# main.py prints the dashboard link first when ENABLE_DASHBOARD=1.
exec python3 main.py

# Relay check: main.py starts _ensure_bot_polling(engine) after OnInit.
# If you see 'Bot relay polling started' in the log, inbound commands work.
