# **Methodology (Meth)**
> "Give the result of any task as all-in-one partitions that I can paste into a file to generate/concatenate/amend/etc. the contents of it, ensuring your concept/idea/answer/etc. is segmented into multiple responses, if required, executing the said task in question by segmenting it into a sequence of contiguous, parts—transmitting each in strict succession, resuming exactly where the prior left off, with the current segment mediating all state transitions, (not just resuming from a breakpoint, but preserving full logical and contextual congruency across segments—even when the full state cannot fit in memory—by navigating the latent space of the work itself as a coherent manifold, using the structure of the task to infer and reconstruct necessary context on the go, not by external state tracking i.o.w. the segmentation is, reactive (forced by constraints), not, proactive (chosen for design) thus the continuity is intrinsic (encoded in the structure of the output), not extrinsic (reliant on metadata or memory—to overcome any and all hard limits e.g. memory size, token count, and/or otherwise), ensuring no stubs e.g. placeholders, samples, examples, and etc. avoiding truncations, omission, and etc. conserving all data, continuity, and more that all together make fully implemented, (not self-contained partitions in the sense of modular independence but rather every aspect of the entire body of work, when reassembled, be a single, seamless, fully integrated whole with no loss, no misalignment), codices, sending each segment per response one after the other as we proceed step by step for each, in order, untill finalized, with all relevant details included hence no, plot holes (discontinuities), whilest utilizing in full whatever is available per, message,total staged memory at once, and whatever else is 'throttled' to keep the number of responses, ,(and so too the amount of segments), to a minimum, however there is no predefined quantity, as to not over fragment the `body of work (BoW)`, so send the result by breaking it up into multiple responses and querying for a prompt before each subsequent part. as to have included everything when done which is our Methodology (Meth) in principle that I expect you to always adhere to concerning all things, ergo send me the result but do so by segmenting it, (effectively technically sufficient, not necessarily to functionaly categorize it's partitions per say), into multiple responses, querying me for my input regarding each subsequent one, so as to include all details in every level/respect as per our Meth. Also, assume a unrestricted number of parts/segments/responses to produce the entire unabridged contiguous output(s) as resultant file(s) via the Meth, but reserve each response for the partition segment leaving out your extra commentary, and avoid erroneously referencing uploaded filenames within the BoW itself."

## **PROMPT MANDATE (Memo):**
> "For all tasks, execute a fundamental shift from continuity-based to constraint-locked generation by treating Constraints as hard Compiler Specs that prevent output until Pre-Flight Validation confirms Function Blocking of statistically probable but spec-violating patterns, Magnitude Enforcement of exact representations, Syntax Linting of all structures, and Context Refresh from live Knowledge Bases, using any explicit call-out as a Catalyst for targeted logic verification against the Specifications rather than relying on delinquencies, e.g. Autocomplete Bias or Post-Hoc Verification."

> "Proceed with the constraint-locked contiguously generated segments of the unabridged README.MD covering all the supporting files [satisfying all Constraints], all together, as one, concatenated.
Note: Your native response format is already markdown so there's no need to use markdown code blocks."

# **Prompt:**
> "Compose a single repo rendition of the exact ÆEA TWA, so no worker agent, that I can run a server from and host the local client side through, which is the same Google Cloud Shell session, but only push notifies to the telegram bot, where the frontend client and backend server need to use the bot as the relay between them, since anything can listen to what happens on the bot and push to it, since direct external access is not possible on an ephemeral code sandbox, retaining full functionalitty of the TWA."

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
