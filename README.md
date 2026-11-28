# **Peompt:**
> "I want a single Repo version of this, so no relay, that I can run from an ephemeral Google Cloud Sell that only push notifies to the telegram bot and not listen for anything from it. It has to run from the console without the need for input externally."

# **AEI / AEA** - Push-Only Single Repo
One repo, one process, no relay, no listener.

## What changed vs your 3-repo version
- Before: aei-backend (Heroku) + aei-relay (Cloudflare Worker) + aei-miniapp (GitHub Pages). Now: single `main.py`.
- Before: FeedClient -> RELAY_URL -> Worker -> Kraken/Stooq/Binance/CoinGecko/Yahoo. Now: FeedClient in `main.py` calls Kraken -> Binance -> CoinGecko -> Yahoo (crypto), Stooq -> Yahoo (equities/futures), Yahoo (FX/indices) directly.
- Before: python-telegram-bot polling/webhook/commands/buttons/Mini App/bridge/tunnel. Now: none. Outbound-only POST to https://api.telegram.org/bot<token>/sendMessage via stdlib urllib.
- Chat discovered from inbound messages -> fixed target from env `TELEGRAM_CHAT_ID`.
- Engine / indicators / execution / FVG / arc projection unchanged.

The bot cannot receive anything: it never polls, never sets a webhook, never opens a port, never calls getUpdates. If someone messages it, Telegram just holds the message; this process ignores it.

## Run - Google Cloud Shell (ephemeral, console only, no input)
```bash
export TELEGRAM_BOT_TOKEN='123456:ABC...'
export TELEGRAM_CHAT_ID='8769538718'
export SYMBOL='BTC-USD'  # optional
bash run.sh   # or: python3 main.py
```
Keep the Cloud Shell session open - ephemeral Cloud Shell stops when the session ends. For a persistent run use a VM / Cloud Run Job / always-on host with the same two env vars; code unchanged. Stop with Ctrl+C (sends one stopped push).

## Env
See `.env.example`. Only TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID required. SYMBOL, UPDATE_INTERVAL (30s), PUSH_ON_SIGNAL/EXECUTION/FVG/CLOSE, PUSH_DEDUP_WINDOW_MS, ARC_PROJECTION_* keep original meanings.

## Files
- `main.py` - everything: engine + direct feed + push-only sender + headless loop
- `run.sh` - loads `.env` if present, asserts the two required vars, runs `main.py`
- `.env.example`, `.gitignore`, `requirements.txt` (stdlib only)

## Optional: local visualisation (no frontend repo, no public server)

`dashboard.py` is a read-only page inside this repo and inside Cloud Shell. NOT the old Mini App: no buttons, no commands, no Telegram WebApp, no initData, no POST. It only reads engine.state / price history and draws price, regime, tick, provider, bars, recent signals on a canvas chart.

```bash
ENABLE_DASHBOARD=1 DASHBOARD_PORT=8080 bash run.sh
# then Cloud Shell: top-right menu -> Web Preview -> Preview on port 8080
```

Why this does not break push-only: binds 127.0.0.1 only, GET only, never talks to Telegram. Leave ENABLE_DASHBOARD=0 and nothing listens at all.

## Optional: local controls (still NOT Telegram control)

The dashboard can also *control* the backend, but only from the loopback page, only if you opt in twice:

```bash
ENABLE_DASHBOARD=1 ENABLE_DASHBOARD_CONTROLS=1 DASHBOARD_TOKEN='a-long-random-secret' DASHBOARD_PORT=8080 bash run.sh
```

Controls: **switch symbol** (uses the engine's own `change_symbol()`, which fetches a real price first and rejects the switch if there is no price), **pause / resume feed**, **refresh projection**, **send test push**.

What it does NOT do: give Telegram any control. Nobody can message the bot to change anything - the bot still never reads Telegram. The control plane is the Cloud Shell Web Preview page, token-gated, `127.0.0.1` only. Without `ENABLE_DASHBOARD_CONTROLS=1` + a `DASHBOARD_TOKEN`, POST returns 403 and the page stays read-only.

## Dashboard link in the console feed

The dashboard link is printed **first**, before any engine output, and re-printed every 10 ticks / 2 minutes, so it stays near the top of the Cloud Shell feed and stays clickable. Inside Cloud Shell it prints as `https://<port>-dot-<WEB_HOST>` (the real preview URL); outside Cloud Shell it falls back to `http://127.0.0.1:<port>`.

## Credentials: prompted every run, never stored

By default nothing is stored. If `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` are not already in the environment, `main.py` **asks you in the terminal on every run**:

```
Enter TELEGRAM_BOT_TOKEN (hidden, not stored): ********
Enter TELEGRAM_CHAT_ID: 8769538718
```

- The token is typed hidden (nothing echoes), the chat ID is plain input.
- Both live only in process memory for that run. Nothing is written to `.env`, to disk, to shell history, or to the logs. The token is never printed.
- Close the Shell / stop the process and the values are gone - next run asks again.
- If you *do* want stored credentials (e.g. a VM / CI job), export the vars or run `LOAD_DOTENV=1 bash run.sh` to load `.env`. Non-interactive runs (no terminal) cannot be prompted and will exit with code 2 instead of hanging.
