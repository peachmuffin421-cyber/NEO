# AEI — Single Backend (local)

One process serves everything. No Heroku, no GitHub Pages, no Cloudflare Worker.

| Old | Now |
|---|---|
| Repo A `aei-miniapp` — GitHub Pages `index.html` | `index.html` served by `app.py` at `GET /` |
| Repo B `aei-backend` — Heroku `app.py` + Telegram bot | `app.py` (same engine, unchanged logic) |
| Repo C `aei-relay` — Cloudflare `worker.js` | `relay.py` — Python port of `worker.js`, in-process at `GET /relay` |

## Run

```bash
pip install -r requirements.txt
./run.sh --no-bot        # local UI only
# open http://127.0.0.1:8765/
./run.sh                 # with Telegram bot (needs TELEGRAM_BOT_TOKEN in .env)
```

## How it fits together

- `GET /` → `app.py` reads `index.html` from the same folder and serves it. The frontend's `DEFAULT_BACKENDS` is now `window.location.origin + '/'`, so it talks to the same backend that served it. `?backend=` still overrides it if you ever need to point at another host.
- `GET /relay?symbol=BTC-USD&kind=price` → `relay.py:dispatch()` — same routing as `worker.js`: Crypto Kraken → Binance → CoinGecko → Yahoo; Equities/Futures Stooq → Yahoo; Forex/Indices Yahoo only. Same symbol maps (278 crypto, 71 futures, 644 equities, 100 forex, 18 indices), same response shapes.
- `app.py` `FeedClient` now defaults `RELAY_URL` to `http://127.0.0.1:<BRIDGE_PORT>/relay` when unset, so the engine feeds from the in-process relay.
- `BRIDGE_TUNNEL` defaults to empty — no cloudflared/ngrok tunnel is spawned. Telegram WebView still works only over HTTPS; for local browser use set `REQUIRE_AUTH=0` (done by `run.sh`).
- `GET /relay/health` mirrors the old Worker `/health` (service `aei-relay`, provider lists, symbol counts).

## What did NOT change

Engine, indicator, regime, execution, projection, toast, and auth logic in `app.py` are untouched except: (1) the three single-backend defaults above, (2) the `/` + `/relay` routes at the top of `do_GET` (before auth), (3) a `--no-bot` mode that starts engine + bridge + feed loop without Telegram polling.

## Delete / archive

The three repos can be archived. Do not deploy `worker.js` anywhere — `relay.py` replaces it. Do not set `RELAY_URL` to the old Worker URL unless you deliberately want the remote relay again.

## Notes

- If the UI ever shows a stale Heroku URL, it came from `localStorage` (`aeea_backend_url`) or `?backend=`. Open the page with no query string, or clear site data.
- `REQUIRE_AUTH=1` (default) still requires `X-Telegram-Init-Data` on `/state`, `/config`, etc. — correct inside Telegram; use `0` for a plain browser.
