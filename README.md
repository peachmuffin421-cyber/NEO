# **Methodology (Meth)**
> "Give the result of any task as all-in-one partitions that I can paste into a file to generate/concatenate/amend/etc. the contents of it, ensuring your concept/idea/answer/etc. is segmented into multiple responses, if required, executing the said task in question by segmenting it into a sequence of contiguous, parts—transmitting each in strict succession, resuming exactly where the prior left off, with the current segment mediating all state transitions, (not just resuming from a breakpoint, but preserving full logical and contextual congruency across segments—even when the full state cannot fit in memory—by navigating the latent space of the work itself as a coherent manifold, using the structure of the task to infer and reconstruct necessary context on the go, not by external state tracking i.o.w. the segmentation is, reactive (forced by constraints), not, proactive (chosen for design) thus the continuity is intrinsic (encoded in the structure of the output), not extrinsic (reliant on metadata or memory—to overcome any and all hard limits e.g. memory size, token count, and/or otherwise), ensuring no stubs e.g. placeholders, samples, examples, and etc. avoiding truncations, omission, and etc. conserving all data, continuity, and more that all together make fully implemented, (not self-contained partitions in the sense of modular independence but rather every aspect of the entire body of work, when reassembled, be a single, seamless, fully integrated whole with no loss, no misalignment), codices, sending each segment per response one after the other as we proceed step by step for each, in order, untill finalized, with all relevant details included hence no, plot holes (discontinuities), whilest utilizing in full whatever is available per, message,total staged memory at once, and whatever else is 'throttled' to keep the number of responses, ,(and so too the amount of segments), to a minimum, however there is no predefined quantity, as to not over fragment the `body of work (BoW)`, so send the result by breaking it up into multiple responses and querying for a prompt before each subsequent part. as to have included everything when done which is our Methodology (Meth) in principle that I expect you to always adhere to concerning all things, ergo send me the result but do so by segmenting it, (effectively technically sufficient, not necessarily to functionaly categorize it's partitions per say), into multiple responses, querying me for my input regarding each subsequent one, so as to include all details in every level/respect as per our Meth. Also, assume a unrestricted number of parts/segments/responses to produce the entire unabridged contiguous output(s) as resultant file(s) via the Meth, but reserve each response for the partition segment leaving out your extra commentary, and avoid erroneously referencing uploaded filenames within the BoW itself."

## **PROMPT MANDATE (Memo):**
> "For all tasks, execute a fundamental shift from continuity-based to constraint-locked generation by treating Constraints as hard Compiler Specs that prevent output until Pre-Flight Validation confirms Function Blocking of statistically probable but spec-violating patterns, Magnitude Enforcement of exact representations, Syntax Linting of all structures, and Context Refresh from live Knowledge Bases, using any explicit call-out as a Catalyst for targeted logic verification against the Specifications rather than relying on delinquencies, e.g. Autocomplete Bias or Post-Hoc Verification."

> "Proceed with the constraint-locked contiguously generated segments of the unabridged README.MD covering all the supporting files [satisfying all Constraints], all together, as one, concatenated.
Note: Your native response format is already markdown so there's no need to use markdown code blocks."

# **Prompt:**
> "Compose a single repo rendition of the exact ÆEA TWA, so no worker agent, that I can run a server from and host the local client side through, which is the same Google Cloud Shell session, but only push notifies to the telegram bot, where the frontend client and backend server need to use the bot as the relay between them, since anything can listen to what happens on the bot and push to it, since direct external access is not possible on an ephemeral code sandbox, retaining full functionalitty of the TWA."

# **AE** *EA — Single Repo Rendition*

Single repo, one process, no worker agent, no webhook, no public server.

## What this is

A single-repo rendition of the AE EA TWA, runnable from one Google Cloud Shell session:

- `main.py` — engine + feed + Telegram bot relay + dashboard launcher
- `dashboard.py` — local TWA-like client, served from the same process
- `run.sh` — runner: prompts for the bot token every session, persists non-token vars to `.env`
- `README.md` — this file

## Architecture: frontend talks only to its own server, bot is the relay

The frontend makes **zero external calls**. No `<script src>`, no `https://` URL, no `?backend=`, no Heroku URL, no `telegram-web-app.js`, no hosted WebApp. It talks only to the server in the same session via relative `fetch()` to `/api/*` and `/toasts`, `/signals`, `/ohlcv`, etc. The server does all external listening/pushing.

Direct external access is not possible on an ephemeral sandbox, so the Telegram bot is the relay between frontend and backend for Telegram-side input/output:

- **Outbound:** backend pushes signal / execution / FVG / close notifications via Bot API `sendMessage`.
- **Inbound:** backend polls Bot API `getUpdates` (outbound HTTPS polling, no inbound port). Messages and callback queries sent to the bot are picked up, executed, and replied to in the same chat. `main.py` still accepts `web_app_data` if Telegram delivers it (legacy inbound), but the dashboard does **not** use `Telegram.WebApp.sendData()` and does not load the Telegram WebApp script. There is no “Send via Telegram WebApp” button.

One handler for both input paths: `main.py:_execute_control(action, params, source, engine)`.

- Path A: dashboard -> `_execute_control(..., source="dashboard")`
- Path B: Telegram -> `_bot_handle_text()` -> `_execute_control(..., source="bot" / "bot_callback" / "bot_webapp")`

Only the bound chat (`TELEGRAM_CHAT_ID`) is accepted for bot input. Other chats are ignored.

Bot sending retries the whole send up to 3 times on transient network / timeout failures. Parse errors still fall through to a plain-text payload. Hard API errors still stop immediately. A single transient timeout no longer makes `/help` or `/symbol` look unresponsive.

Bot command parsing uses Telegram's authoritative `bot_command` entity span when one is present, then joins split commands (see Bot commands). Hyphen and underscore spellings are the same command, and an `@BotName` suffix is stripped. Plain text that is not a command returns a help hint, not a half-empty status block.

## Execution: SIMULATED, no broker

There is no broker connection, no MT4 `OrderSend`, no real account.

- Orders live only in engine memory (`Order` list). They do not survive a restart.
- Every execution push, bot reply, and dashboard order element says SIMULATED.
- Fills are instant at the last price. SL / TP are price levels stored on the simulated order. No real fill, slippage model, partial fill, or account / balance / equity / margin.

## Engine: history determines state

Engine / indicators / FVG / arc-length projection behaviour is carried over from the audited port, with one determination rule: **history determines state, not just the indicator matrix.**

On startup seed, `/symbol` change, `/reset`, and `/start_feed`, the engine re-determines from the bars already in `ohlcv_history` — without fetching anything — by replaying every bar through the real tick path:

- Each bar is fed to the tick handler with `ohlcv_history` set to the prefix ending at that bar, so each bar's normalization sees the last bars ending at that bar.
- The state machine runs for every bar: regime, `k` / `l`, `HH` / `LL`, Premium / Discount, `prime` / `dime` / `mem` / `tag`, signal, `D` / `E`, `m` / `n`.
- `prime` / `dime` / `mem` / `tag` are reset to `-1` before replay, so a re-determine cannot inherit stale live values.
- The arc projection is computed once at the end of replay, not once per replayed bar.
- The bar clock is anchored on the last historical bar, so the first live tick in the same minute updates that bar instead of appending a duplicate bar for the same minute.

During replay, live-only side effects are suppressed and restored: no orders, no toasts, no pushes, no Telegram sends, no trailing-stop closes, no per-execution projection. Live orders, live price history, tick, and signal history are preserved. A branch reset (`GF`) during replay clears the flag without wiping the replay in progress.

The live tick path already recomputes every matrix column each tick, so bar close does **not** re-run a full determination. Full determination happens only at seed / reset / symbol change / start-feed.

`/reset` preserves history and re-determines from the preserved bars instead of re-downloading them.

Startup replay can take ~30 s for 200 bars. That is not a hang: no orders or toasts are emitted during replay. Do not Ctrl+C during it unless you mean to stop the engine.

The only execution change from the audited port is the one stated above: MT4 broker execution is replaced by in-memory simulated orders, labelled SIMULATED everywhere.

## Dashboard: TWA-like, controls server from within

Binds `127.0.0.1` only. View it via Cloud Shell Web Preview. Auto-refreshes every 5 s.

- Candlestick chart from engine OHLCV: bullish blue, bearish red, crosshair with OHLC readout
- Dashed purple arc-length projection path
- FVG horizontal lines (engine + manual display-only overlays)
- Engine panel: symbol, price, regime, tick, m / n, signal, provider, bars, signals, open simulated orders
- Premium / Discount chart uses the same `market_imbalance = m - n - 2` as the Engine panel and `GET /api/state`, not raw `m - n`, so the chart and the panel can never disagree on regime
- Order ticket: side, lot, SL, TP, place simulated order, close by ticket, close all
- Settings panel: current settings, apply StopLoss / TakeProfit / lot via `apply_settings`
- Symbol switch, pause / resume feed, projection refresh, test push
- Open simulated orders table with per-ticket close
- Projection meta, FVG list, recent signals / executions, bot relay log
- Extra original-TWA pieces restored: symbol picker, timeframe picker (1m/5m/15m/1h/4h/1d aggregation in browser), chart-type CANDLES/LINE, CHART/GRID/REGIME views, indicator subpanels (RSI, CCI, Stochastic, ADX, Momentum, MFI), Bollinger family + volume overlays, regime map, toast stack, log view, help modal

### Bollinger family

The Bollinger overlay is a family, not a single band: **58 periods, 3–60 inclusive**, multiplier 2.0, population standard deviation, `upper = mean + 2·sd`, `lower = mean − 2·sd`.

- Upper bands are **green** (`#00ff88`).
- Lower bands are **white** (`#ffffff`).
- No mid band is drawn.
- Bands are drawn at low alpha and line width 1, so 116 lines (58 upper + 58 lower) stay readable.
- One toggle controls the whole family: the **BB** button / `showBB`. There is no per-period toggle.
- The chart's y-range includes the family extremes, so toggling BB on cannot clip the outer bands.
- `GET /bollinger` returns the full family for the current closes. `GET /api/state` exposes `bollinger_periods`, `bollinger_count`, `bollinger_mult`, and the two colors. The client computes the drawn family from the OHLCV already in state.

Controls are a separate opt-in: `ENABLE_DASHBOARD_CONTROLS=1` + `DASHBOARD_TOKEN=<secret>`. Without both, `POST /api/control` returns 403.

## Bot commands

Send these to the bot in Telegram. All execution is simulated (see Execution).

```
/help  /start
/status
/regime
/signal
/indicators
/fvg
/fvg_add <price> [top|bott]   e.g. /fvg_add 91000 bott
/chart
/projection
/diagnostics
/reset
/start_feed
/stop_feed
/symbol SYM            e.g. /symbol ETH-USD — bare /symbol shows the current symbol, usage, and supported symbols
/pause
/resume
/orders
/order BUY|SELL [lot] [sl] [tp]   e.g. /order BUY 0.01 90 110
/close <ticket|all>
/settings
/test_push
/info
/probe
/health
/webapp
/whoami
```

Split forms work too: `/start feed`, `/stop feed`, `/test push`, `/rebuild yf` (no rebuild step exists in single-repo; it answers that Yahoo is a direct fallback). `/webgui` and `/mini` route to the same handler as `/webapp`.

`/webapp` does **not** open a hosted Telegram WebApp and does not return a Heroku / tunnel URL. It returns the local dashboard link (`http://127.0.0.1:<port>/`) plus the Cloud Shell Web Preview hint for that port.

JSON relay format is also accepted:

```json
{"action":"symbol","symbol":"ETH-USD"}
{"action":"order","side":"BUY","lot":"0.01","sl":"90","tp":"110"}
{"action":"pause"}
```

`/symbol` with no argument is not an error: it returns the current symbol, usage, examples, and the supported list, even when the engine has not started yet.

## Run

```bash
bash run.sh
```

`run.sh` behaviour (one prompt helper, one preflight, one var-list source of truth):

- `TELEGRAM_BOT_TOKEN`: prompted hidden every session restart, exported in memory only, never written to `.env` or disk. If it is already exported in this shell, it is reused for this run only. Prompted **after** `.env` is written, so it can never land in `.env`.
- Everything else is persisted to `.env` (mode 600) and reloaded next run: `TELEGRAM_CHAT_ID`, `SYMBOL`, `UPDATE_INTERVAL`, `ENABLE_DASHBOARD`, `DASHBOARD_PORT`, `ENABLE_DASHBOARD_CONTROLS`, `DASHBOARD_TOKEN`, plus any `PUSH_*` vars in the environment.
- If `.env` ever contains a `TELEGRAM_BOT_TOKEN` line, `run.sh` strips it on load and never writes it back — including indented or spaced variants such as ` TELEGRAM_BOT_TOKEN=...` or `TELEGRAM_BOT_TOKEN =...`.
- Defaults if unset: `SYMBOL=BTC-USD`, `UPDATE_INTERVAL=30`, `ENABLE_DASHBOARD=1`, `DASHBOARD_PORT=8080`, `ENABLE_DASHBOARD_CONTROLS=0`.
- Shell-exported vars win over `.env` and are saved back. Values containing spaces are preserved: shell values are saved/restored without space-splitting, and `.env` values are written quoted so they round-trip through `source .env`. Prompted values are trimmed of leading/trailing whitespace only — internal spaces are kept, so a `DASHBOARD_TOKEN` passphrase containing spaces is not corrupted.
- Config is validated before starting: `UPDATE_INTERVAL` must be a positive integer, `DASHBOARD_PORT` must be 1–65535, `ENABLE_DASHBOARD` / `ENABLE_DASHBOARD_CONTROLS` must be `0` or `1`. Bad config exits with a clear message instead of a silent engine crash.
- Empty `DASHBOARD_TOKEN` is rejected when controls are on, like the other prompts. Preflight before starting: `python3` must exist, `main.py` must exist, `dashboard.py` must exist when the dashboard is enabled. A port that already looks in use prints a warning.

```bash
bash run.sh --help    # usage, no prompts, no .env write
bash run.sh --check   # compile main.py + dashboard.py, validate config, report, exit 0.
                      # No prompts, no .env write, engine is NOT started.
```

`main.py` prints the dashboard link first, verifies `/health`, and re-prints the link after every iteration.

## Dashboard endpoints

- `GET /` — TWA-like dashboard HTML
- `GET /api/state` — live state: price, regime, tick, m/n (`market_imbalance = m - n - 2`, `market_regime` from that value), signal, OHLCV, projection, orders, settings, FVG, bot log, Bollinger family metadata, `simulated: true`
- `GET /bollinger` — Bollinger family for the current closes: periods 3–60, multiplier, colors, full `{period: [{upper, lower} | null, …]}` series
- `GET /health` — `{"ok":true,"dashboard":"twa-like","simulated":true,"bot_relay":"getUpdates-polling"}`
- `POST /api/control` — `{action, token, ...params}`. Requires controls enabled + `DASHBOARD_TOKEN` (body `token` or `X-Dashboard-Token` header). Actions: all `_execute_control` actions (see Bot commands), plus `fvg_add` / `fvg_clear` handled locally in the dashboard.
- Original TWA compat: `GET /toasts /signals /ohlcv /fvg /indicators /regime-map /miniapp-state /log /status /orders /settings /projection /diagnostics /handshake`, `POST /projection/refresh /symbol /orders`

## Feed

Direct, no Cloudflare Worker:

- Crypto: Kraken -> Binance -> CoinGecko -> Yahoo
- Equities / futures: Stooq -> Yahoo
- Forex / indices: Yahoo

## Limits

- Orders, toast buffer, bot command log, and engine state are in-memory. Restart clears simulated orders.
- Dashboard is loopback only. It is not a public server. No Heroku, no tunnel, no hosted WebApp.
- Bot input is polling-based. There is a short poll delay between sending a Telegram command and its execution.
- History replay on seed / reset / symbol change / start-feed can take ~30 s for 200 bars (see Engine). Live ticks are not blocked by a per-bar-close re-determine.