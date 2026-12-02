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

## Architecture: bot is the relay

Direct external access is not possible on an ephemeral sandbox, so the Telegram bot is the relay between frontend and backend.

- **Outbound:** backend pushes signal / execution / FVG / close notifications via Bot API `sendMessage`.
- **Inbound:** backend polls Bot API `getUpdates` (outbound HTTPS polling, no inbound port). Messages, callback queries, and WebApp `web_app_data` sent to the bot are picked up, executed, and replied to in the same chat.
- **Inside client side:** the dashboard calls the same shared handler directly via loopback `POST /api/control`.

One handler for both input paths: `main.py:_execute_control(action, params, source, engine)`.

- Path A: dashboard -> `_execute_control(..., source="dashboard")`
- Path B: Telegram -> `_bot_handle_text()` -> `_execute_control(..., source="bot" / "bot_callback" / "bot_webapp")`

Only the bound chat (`TELEGRAM_CHAT_ID`) is accepted for bot input. Other chats are ignored.

## Execution: SIMULATED, no broker

There is no broker connection, no MT4 `OrderSend`, no real account.

- Orders live only in engine memory (`Order` list). They do not survive a restart.
- Every execution push, bot reply, and dashboard order element says SIMULATED.
- Fills are instant at the last price. SL / TP are price levels stored on the simulated order. No real fill, slippage model, partial fill, or account / balance / equity / margin.

## Dashboard: TWA-like, controls server from within

Binds `127.0.0.1` only. View it via Cloud Shell Web Preview. Auto-refreshes every 5 s.

- Candlestick chart from engine OHLCV: bullish blue, bearish red, crosshair with OHLC readout
- Dashed purple arc-length projection path
- FVG horizontal lines (engine + manual display-only overlays)
- Engine panel: symbol, price, regime, tick, m / n, signal, provider, bars, signals, open simulated orders
- Order ticket: side, lot, SL, TP, place simulated order, close by ticket, close all
- Settings panel: current settings, apply StopLoss / TakeProfit / lot via `apply_settings`
- Symbol switch, pause / resume feed, projection refresh, test push
- Open simulated orders table with per-ticket close
- Projection meta, FVG list, recent signals / executions, bot relay log
- Extra original-TWA pieces restored: symbol picker, timeframe picker (1m/5m/15m/1h/4h/1d aggregation in browser), chart-type CANDLES/LINE, CHART/GRID/REGIME views, indicator subpanels (RSI, CCI, Stochastic, ADX, Momentum, MFI), Bollinger + volume overlays, regime map, toast stack, log view, help modal

Controls are a separate opt-in: `ENABLE_DASHBOARD_CONTROLS=1` + `DASHBOARD_TOKEN=<secret>`. Without both, `POST /api/control` returns 403.

When opened inside Telegram as a WebApp, the dashboard detects `Telegram.WebApp.initData` and enables **Send via Telegram WebApp**, which uses `Telegram.WebApp.sendData()` so the command arrives as `web_app_data` and is handled by the same relay path.

## Bot commands

Send these to the bot in Telegram. All execution is simulated.

```
/help
/status
/symbol SYM            e.g. /symbol ETH-USD
/pause
/resume
/projection
/orders
/order BUY|SELL [lot] [sl] [tp]   e.g. /order BUY 0.01 90 110
/close <ticket|all>
/settings
/test_push
```

JSON relay format is also accepted:

```json
{"action":"symbol","symbol":"ETH-USD"}
{"action":"order","side":"BUY","lot":"0.01","sl":"90","tp":"110"}
{"action":"pause"}
```

## Run

```bash
bash run.sh
```

`run.sh` behaviour:

- `TELEGRAM_BOT_TOKEN`: prompted hidden every session restart, exported in memory only, never written to `.env` or disk. If it is already exported in this shell, it is reused for this run only.
- Everything else is persisted to `.env` (mode 600) and reloaded next run: `TELEGRAM_CHAT_ID`, `SYMBOL`, `UPDATE_INTERVAL`, `ENABLE_DASHBOARD`, `DASHBOARD_PORT`, `ENABLE_DASHBOARD_CONTROLS`, `DASHBOARD_TOKEN`, plus any `PUSH_*` vars in the environment.
- If `.env` ever contains a `TELEGRAM_BOT_TOKEN` line, `run.sh` strips it on load and never writes it back.
- Defaults if unset: `SYMBOL=BTC-USD`, `UPDATE_INTERVAL=30`, `ENABLE_DASHBOARD=1`, `DASHBOARD_PORT=8080`, `ENABLE_DASHBOARD_CONTROLS=0`.

`main.py` prints the dashboard link first, verifies `/health`, and re-prints the link after every iteration.

## Dashboard endpoints

- `GET /` — TWA-like dashboard HTML
- `GET /api/state` — live state: price, regime, tick, m/n, signal, OHLCV, projection, orders, settings, FVG, bot log, `simulated: true`
- `GET /health` — `{"ok":true,"dashboard":"twa-like","simulated":true,"bot_relay":"getUpdates-polling"}`
- `POST /api/control` — `{action, token, ...params}`. Requires controls enabled + `DASHBOARD_TOKEN` (body `token` or `X-Dashboard-Token` header). Actions: `symbol`, `pause`, `resume`, `projection`, `test_push`, `order`, `close`, `orders`, `settings`, `apply_settings`, `status`.
- Original TWA compat: `GET /toasts /signals /ohlcv /fvg /indicators /regime-map /miniapp-state /log /status /orders /settings /projection /diagnostics /handshake`, `POST /projection/refresh /symbol /orders`

## Feed

Direct, no Cloudflare Worker:

- Crypto: Kraken -> Binance -> CoinGecko -> Yahoo
- Equities / futures: Stooq -> Yahoo
- Forex / indices: Yahoo

## Engine

Engine / indicators / FVG / arc-length projection behaviour is carried over from the audited port. The only execution change is the one stated above: MT4 broker execution is replaced by in-memory simulated orders, labelled SIMULATED everywhere.

## Limits

• Orders, toast buffer, bot command log, and engine state are in-memory. Restart clears simulated orders.
• Dashboard is loopback only. It is not a public server.
• Bot input is polling-based. There is a short poll delay between sending a Telegram command and its execution.