"""Local TWA-like dashboard for the single-repo engine (dashboard.py).

Binds 127.0.0.1 only. View via Cloud Shell Web Preview.
- GET / -> TWA-like dashboard HTML (candlestick, FVG, arc projection, order ticket, settings)
- GET /api/state -> live state: price, regime, tick, m/n, signal, OHLCV, projection, orders, settings, FVG, bot log, simulated:true
- GET /health -> {"ok":true,"dashboard":"twa-like","simulated":true,"bot_relay":"getUpdates-polling"}
- POST /api/control -> {action, token, ...params} via main.py:_execute_control when available.
  Actions: symbol, pause, resume, projection, test_push, order, close, orders, settings, apply_settings, status.
- Original TWA compat: GET /toasts /signals /ohlcv /fvg /indicators /regime-map /miniapp-state /log /status /orders /settings /projection /diagnostics
- Controls opt-in: ENABLE_DASHBOARD_CONTROLS=1 + DASHBOARD_TOKEN. Without both, POST /api/control returns 403.
- When opened inside Telegram as a WebApp, detects Telegram.WebApp.initData and enables
  Send via Telegram WebApp using Telegram.WebApp.sendData() -> web_app_data -> same relay path.
Execution is SIMULATED everywhere: no broker, no MT4 OrderSend, instant fill at last price.
"""
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime
from decimal import Decimal

ENGINE = None
CONTROLS_ENABLED = False
DASHBOARD_TOKEN = ""
PAUSED = {"paused": False}
SYMBOL_MAP = {}
SYMBOL = "BTC-USD"
MANUAL_FVG = []
# Bollinger family: 58 periods, 3..60 inclusive, multiplier 2.0.
# Upper bands are green, lower bands are white. No mid band is drawn:
# the family is defined by its upper/lower envelope pair per period.
BOLLINGER_PERIODS = list(range(3, 61))
BOLLINGER_MULT = 2.0
BOLLINGER_UPPER_COLOR = "#00ff88"
BOLLINGER_LOWER_COLOR = "#ffffff"

def _bollinger_family(closes):
    """Return {period: [{upper, lower} | None, ...]} for periods 3..60.

    Population standard deviation, multiplier 2.0, same formula the
    dashboard's single-period bollinger() used. ``None`` where fewer
    than ``period`` closes are available. Pure function, no engine
    dependency, so it is unit-testable standalone.
    """
    out = {}
    n = len(closes or [])
    for period in BOLLINGER_PERIODS:
        series = []
        for i in range(n):
            if i < period - 1:
                series.append(None)
                continue
            w = list(closes[i - period + 1:i + 1])
            m = sum(w) / period
            var = sum((x - m) ** 2 for x in w) / period
            sd = var ** 0.5
            series.append({"upper": m + BOLLINGER_MULT * sd,
                           "lower": m - BOLLINGER_MULT * sd})
        out[period] = series
    return out

def _dec_to_float(v):
    try:
        if isinstance(v, Decimal):
            return float(v)
        return float(v)
    except Exception:
        try:
            return float(str(v))
        except Exception:
            return 0.0

def _main_module():
    # __main__ is main.py in the real run. When main.py is imported under
    # another name (tests, embedding), also search loaded modules for the relay.
    try:
        import __main__ as m
        if hasattr(m, "_execute_control"):
            return m
    except Exception:
        pass
    try:
        import sys
        for mod in list(sys.modules.values()):
            try:
                if mod is not None and hasattr(mod, "_execute_control") and mod is not globals():
                    return mod
            except Exception:
                continue
    except Exception:
        pass
    try:
        import __main__ as m
        return m
    except Exception:
        return None

def _bot_log_list():
    m = _main_module()
    try:
        if m is not None and hasattr(m, "_BOT_LOG"):
            return list(getattr(m, "_BOT_LOG"))
    except Exception:
        pass
    return []

def _toast_list():
    m = _main_module()
    try:
        if m is not None and hasattr(m, "_TOAST_BUFFER"):
            return list(getattr(m, "_TOAST_BUFFER"))[-40:]
    except Exception:
        pass
    return []

def _log_list():
    m = _main_module()
    try:
        if m is not None and hasattr(m, "_LOG_BUFFER"):
            return list(getattr(m, "_LOG_BUFFER"))[-40:]
    except Exception:
        pass
    return []

def _fvg_list():
    out = []
    try:
        if ENGINE is not None:
            st = ENGINE.state
            for i, p in enumerate(list(getattr(st, "BL", []))):
                t = st.BL_type[i] if i < len(getattr(st, "BL_type", [])) else "top"
                out.append({"price": str(p), "type": str(t), "source": "engine", "idx": i})
    except Exception:
        pass
    for f in list(MANUAL_FVG):
        out.append(dict(f))
    return out

def _ohlcv_list(limit=200):
    out = []
    try:
        if ENGINE is not None:
            for row in list(getattr(ENGINE, "ohlcv_history", []))[-limit:]:
                out.append({"open": _dec_to_float(row.get("open")), "high": _dec_to_float(row.get("high")), "low": _dec_to_float(row.get("low")), "close": _dec_to_float(row.get("close")), "volume": _dec_to_float(row.get("volume", 0)), "timestamp": str(row.get("timestamp", "")), "provider": str(row.get("provider", ""))})
    except Exception:
        pass
    return out

def _state():
    eng = ENGINE
    if eng is None:
        return {"error": "engine not started", "simulated": True}
    st = eng.state
    try:
        idx = st.Z - (st.y + 1)
    except Exception:
        idx = -1
    regime = st.Regime[idx] if 0 <= idx < len(st.Regime) else "Unknown"
    try:
        sig = eng.get_signal_status()
    except Exception:
        sig = {}
    try:
        proj = eng.get_projection()
    except Exception:
        proj = {"path": [], "meta": {}}
    try:
        orders = eng.list_orders()
    except Exception:
        orders = []
    try:
        settings = eng.get_settings()
    except Exception:
        settings = {}
    try:
        regime_map = eng.get_regime_map()
    except Exception:
        regime_map = []
    ohlcv = _ohlcv_list(200)
    hist = [r["close"] for r in ohlcv]
    indicators = {}
    try:
        for name in ("RSI", "CCI", "Stochastic", "ADX", "Momentum", "MFI"):
            try:
                indicators[name] = eng.get_indicator_series(name, 80)
            except Exception:
                pass
    except Exception:
        pass
    recent = []
    try:
        # FIX: signal_history records are dicts, not objects. getattr(x, ...)
        # returned None for every field, so the dashboard showed 20 blank
        # signals. Read dicts with .get(), objects with getattr().
        def _sig(x):
            if isinstance(x, dict):
                return {"kind": "signal", "tick": x.get("tick"), "price": str(x.get("price", "")),
                        "type": str(x.get("type", "")), "regime": str(x.get("regime", ""))}
            return {"kind": "signal", "tick": getattr(x, "tick", None),
                    "price": str(getattr(x, "price", "")), "type": str(getattr(x, "type", ""))}
        recent = [_sig(x) for x in list(getattr(st, "signal_history", []))[-20:]]
    except Exception:
        pass
    for t in _toast_list()[-20:]:
        try:
            recent.append({"kind": t.get("kind", ""), "tick": t.get("tick", ""), "price": str(t.get("price", "")), "event": t.get("event", ""), "reason": t.get("reason", ""), "sub": t.get("sub", ""), "type": t.get("type", ""), "action": t.get("action", "")})
        except Exception:
            pass
    return {"symbol": globals().get("SYMBOL", "?"), "price": str(getattr(st, "price", "")), "regime": str(regime), "tick": int(getattr(st, "tick", 0)), "m": int(getattr(sig, "m_count", 0)) if isinstance(sig, dict) else 0, "n": int(getattr(sig, "n_count", 0)) if isinstance(sig, dict) else 0, "m_count": int(sig.get("m_count", 0)) if isinstance(sig, dict) else 0, "n_count": int(sig.get("n_count", 0)) if isinstance(sig, dict) else 0, "h": int(sig.get("h_bar", 0)) if isinstance(sig, dict) else 0, "signal": str(getattr(st, "signal", "")), "signal_level": str(getattr(st, "signal", "")), "signal_status": sig, "provider": str(getattr(st, "last_provider", "")), "bars": int(getattr(st, "bar_close_count", 0)), "signals": len(getattr(st, "signal_history", [])), "history": hist, "ohlcv": ohlcv, "projection": proj, "orders": orders, "settings": settings, "fvg": _fvg_list(), "fvgs": _fvg_list(), "regime_map": regime_map, "indicators": indicators, "recent": recent, "bot_log": _bot_log_list(), "bot_relay": "getUpdates-polling", "bollinger_periods": list(BOLLINGER_PERIODS), "bollinger_count": len(BOLLINGER_PERIODS), "bollinger_mult": BOLLINGER_MULT, "bollinger_upper_color": BOLLINGER_UPPER_COLOR, "bollinger_lower_color": BOLLINGER_LOWER_COLOR, "simulated": True, "updated": datetime.now().isoformat(timespec="seconds"), "controls": CONTROLS_ENABLED, "paused": PAUSED["paused"], "symbols": sorted(list(SYMBOL_MAP.keys()))[:200] if SYMBOL_MAP else ["BTC-USD", "ETH-USD", "SOL-USD", "XRP-USD", "ADA-USD", "DOGE-USD", "LTC-USD", "LINK-USD", "AAPL", "GC=F"]}

def _do_control(action, params):
    action = str(action or "").strip()
    # Manual FVG overlay (display-only, engine FVG lines are engine-generated)
    if action == "fvg_add":
        try:
            price = str(params.get("price", "")).strip()
            typ = str(params.get("type", "top")).strip().lower()
            if price:
                MANUAL_FVG.append({"price": price, "type": typ if typ in ("top", "bott", "bottom") else "top", "source": "manual", "idx": len(MANUAL_FVG)})
                return {"ok": True, "fvg": _fvg_list(), "simulated": True}
        except Exception as e:
            return {"error": str(e), "simulated": True}
        return {"error": "price_required", "simulated": True}
    if action == "fvg_clear":
        MANUAL_FVG.clear()
        return {"ok": True, "fvg": _fvg_list(), "simulated": True}
    m = _main_module()
    if m is not None and hasattr(m, "_execute_control"):
        try:
            return m._execute_control(action, params, source="dashboard", engine=ENGINE)
        except Exception as e:
            return {"error": str(e), "simulated": True}
    # Fallback if main.py relay is not loaded (dashboard run standalone)
    if ENGINE is None:
        return {"error": "engine not started", "simulated": True}
    try:
        if action == "pause":
            PAUSED["paused"] = True
            return {"ok": True, "paused": True, "simulated": True}
        if action == "resume":
            PAUSED["paused"] = False
            return {"ok": True, "paused": False, "simulated": True}
        if action == "symbol":
            return ENGINE.change_symbol(str(params.get("symbol", "")).upper())
        if action == "projection":
            ENGINE._project_arc_length(trigger="manual_refresh")
            return ENGINE.get_projection()
        if action == "test_push":
            return {"ok": True, "simulated": True}
        if action == "order":
            _o = ENGINE.place_order(str(params.get("side", "BUY")).upper(), Decimal(str(params.get("lot", "0.01"))), Decimal(str(params.get("sl", "0"))), Decimal(str(params.get("tp", "0"))))
            _o["simulated"] = True; _o["note"] = "SIMULATED - instant fill at last price, no broker"; return _o
        if action == "close":
            t = str(params.get("ticket", ""))
            _c = ENGINE.close_order(all=(t.lower() == "all")) if t.lower() == "all" else ENGINE.close_order(ticket=int(t))
            _c["simulated"] = True; return _c
        if action == "orders":
            return {"ok": True, "orders": ENGINE.list_orders(), "simulated": True}
        if action == "settings":
            return {"ok": True, "settings": ENGINE.get_settings(), "simulated": True}
        if action == "apply_settings":
            return ENGINE.apply_settings({k: v for k, v in params.items() if k not in ("action", "token")})
        if action == "status":
            return {"ok": True, "simulated": True, "signal_status": ENGINE.get_signal_status(), "orders": ENGINE.list_orders(), "settings": ENGINE.get_settings()}
        return {"error": "unknown_action", "action": action, "simulated": True}
    except Exception as e:
        return {"error": str(e), "simulated": True}

HTML = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>AE EA - TWA-like dashboard (SIMULATED)</title>
<style>
body{font-family:system-ui,sans-serif;background:#050510;color:#aaccff;margin:0;padding:10px}
h1{font-size:18px;margin:0 0 4px}.sub{color:#6688aa;font-size:12px;margin-bottom:10px}
.badge{display:inline-block;background:#1d2b22;color:#7ee2a8;border-radius:99px;padding:2px 10px;font-size:12px}
.badge.warn{background:#2b211d;color:#f0b35e}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px;margin-bottom:10px}
.card{background:#0a0a18;border:1px solid #335577;border-radius:10px;padding:10px}
.card .k{color:#6688aa;font-size:11px;text-transform:uppercase}.card .v{font-size:20px;margin-top:2px}
.toolbar{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}
button,select,input{background:#14203a;color:#aaccff;border:1px solid #4488aa;border-radius:6px;padding:6px 10px;font-size:13px}
button.primary{background:#224466;color:#fff}button.danger{background:#4a1a26;border-color:#ff4466}
button.active{background:#00ff88;color:#000}
canvas{width:100%;height:320px;background:#050510;border:1px solid #335577;border-radius:10px;display:block}
table{width:100%;border-collapse:collapse;font-size:13px;margin-top:8px}td,th{border-bottom:1px solid #232a3d;padding:6px 8px;text-align:left}th{color:#6688aa}
.panel{background:#0a0a18;border:1px solid #335577;border-radius:10px;padding:10px;margin-bottom:10px}
.flex{display:flex;flex-wrap:wrap;gap:10px}.flex>*{flex:1 1 280px}
.modal{position:fixed;inset:0;background:rgba(0,0,0,.7);display:none;align-items:center;justify-content:center;z-index:99}
.modal.open{display:flex}.modalBox{background:#0a0a18;border:1px solid #4488aa;border-radius:10px;padding:14px;max-width:520px;width:92%;max-height:88vh;overflow:auto}
.row{display:flex;gap:8px;align-items:center;margin:6px 0;flex-wrap:wrap}.row label{min-width:90px;color:#6688aa;font-size:13px}
.symItem{padding:8px;border-bottom:1px solid #232a3d;cursor:pointer}.symItem:hover{background:#224466}
.toast{border:1px solid #335577;border-radius:8px;padding:8px;margin:4px 0;font-size:12px}
.small{font-size:12px;color:#6688aa}
</style>
<h1>AE EA &mdash; TWA-like dashboard <span class=badge>SIMULATED &middot; NO BROKER</span> <span class=badge warn id=connBadge>bot relay: getUpdates-polling</span></h1>
<div class=sub>Push-only is gone. Bot commands, dashboard controls, and Telegram WebApp sendData all go through the same handler. Execution is SIMULATED: instant fill at last price, no broker, no real fill. Auto-refreshes every <span id=ival>5</span>s. <span id=webappNote></span></div>
<div class=toolbar>
<button id=btnSymbol onclick="openSymbol()">Symbol: <span id=symLabel>BTC-USD</span> &#9662;</button>
<button onclick="openTF()">TF: <span id=tfLabel>1m</span> &#9662;</button>
<button id=btnChartType onclick="toggleChartType()">CANDLES</button>
<button id=btnViewChart onclick="setView('chart')" class=active>CHART</button>
<button id=btnViewGrid onclick="setView('grid')">GRID</button>
<button id=btnViewRegime onclick="setView('regime')">REGIME</button>
<button onclick="openIndicator()">+ IND</button>
<button onclick="toggleFvgPanel()">&#8497;_VG list</button>
<button id=btnBB onclick="toggleBB()" title="Bollinger family: 58 periods, 3-60. Upper = green, lower = white.">BB</button>
<button id=btnVol onclick="toggleVol()">VOL</button>
<button id=btnArc onclick="toggleArc()">ARC</button>
<button onclick="ctl('projection')">Refresh projection</button>
<button onclick="openSettings()">Settings</button>
<button onclick="openHelp()">Help</button>
<label><input type=checkbox id=chkWebApp> Send via Telegram WebApp</label>
</div>
<div class=grid id=cards></div>
<div id=viewChart>
<div style="display:flex;justify-content:space-between"><b id=chartHeader>Chart</b><span id=crosshairReadout class=small>Hover chart for OHLC + crosshair</span></div>
<canvas id=chartCanvas width=900 height=320></canvas>
<div class=small>Blue = bullish candle &middot; Red = bearish candle &middot; Dashed purple = arc-length projection &middot; Blue horizontal = FVG top &middot; Red horizontal = FVG bott &middot; Green = Bollinger upper (58 periods, 3-60) &middot; White = Bollinger lower (58 periods, 3-60)</div>
<div id=subPanelStack></div>
</div>
<div id=viewGrid style="display:none"><h3>OHLCV grid</h3><table><thead><tr><th>Time</th><th>Open</th><th>High</th><th>Low</th><th>Close</th><th>Volume</th></tr></thead><tbody id=gridBody></tbody></table></div>
<div id=viewRegime style="display:none"><h3>Regime map</h3><table><thead><tr><th>Idx</th><th>Regime</th><th>k</th><th>l</th><th>Premium</th><th>Discount</th><th>HH</th><th>LL</th></tr></thead><tbody id=regimeBody></tbody></table></div>
<div class=flex>
<div class=panel><h3>Order ticket - SIMULATED</h3>
<div class=row><label>Side</label><select id=otSide><option>BUY</option><option>SELL</option></select></div>
<div class=row><label>Lot</label><input id=otLot value="0.01"></div>
<div class=row><label>SL</label><input id=otSL value="0"></div>
<div class=row><label>TP</label><input id=otTP value="0"></div>
<div class=row><button class=primary onclick="placeOrder()">PLACE simulated order</button><button class=danger onclick="ctl('close',{ticket:'all'})">CLOSE ALL</button></div>
<div id=orderResult class=small></div>
<h4>Open simulated orders</h4><table><thead><tr><th>Ticket</th><th>Side</th><th>Entry</th><th>SL</th><th>TP</th><th>Lot</th><th>PnL</th><th></th></tr></thead><tbody id=ordersBody></tbody></table>
</div>
<div class=panel><h3>Projection</h3><div id=projMeta></div><h3>FVG list</h3><div id=fvgList></div>
<div class=row><input id=fvgPrice placeholder="price"><select id=fvgType><option value=top>top (blue)</option><option value=bott>bott (red)</option></select><button onclick="addFvg()">Add manual FVG</button><button onclick="ctl('fvg_clear',{})">Clear manual</button></div>
<div class=small>Engine FVG lines are engine-generated. Manual lines are display-only overlays.</div>
</div>
</div>
<div class=panel><h3>Engine</h3><div id=enginePanel></div><h3>Bot relay log</h3><div id=botLog></div><h3>Recent signals / executions / toasts</h3><div id=toastStack></div></div>
<div class=panel><h3>Controls</h3>
<div class=row><label>Control token</label><input id=token type=password placeholder="DASHBOARD_TOKEN"><span class=small>Required when controls are enabled.</span></div>
<div class=row><label>Symbol</label><select id=symSelect></select><input id=symCustom placeholder="or type e.g. SOL-USD"><button onclick="changeSymbol()">Switch symbol</button></div>
<div class=row><button onclick="ctl('pause')">Pause feed</button><button onclick="ctl('resume')">Resume feed</button><button onclick="ctl('start_feed')">Seed 200-bar history</button><button onclick="ctl('projection')">Refresh projection</button><button onclick="ctl('test_push')">Send test push</button><button onclick="ctl('status')">Status</button><button onclick="ctl('settings')">Settings</button></div>
<div id=ctlResult class=small></div></div>
<div id=modalSymbol class=modal><div class=modalBox><h3>Symbol picker</h3><input id=symSearch placeholder="Search symbol..." oninput="renderSymbols()"><div id=symList></div><button onclick="closeModal('modalSymbol')">Close</button></div></div>
<div id=modalTF class=modal><div class=modalBox><h3>Timeframe</h3><div id=tfList></div><button onclick="closeModal('modalTF')">Close</button></div></div>
<div id=modalInd class=modal><div class=modalBox><h3>Add indicator subpanel</h3><div id=indList></div><button onclick="closeModal('modalInd')">Close</button></div></div>
<div id=modalSettings class=modal><div class=modalBox><h3>Settings - SIMULATED</h3><div id=settingsForm></div><div class=row><button class=primary onclick="saveSettings()">Save</button><button onclick="closeModal('modalSettings')">Cancel</button></div></div></div>
<div id=modalHelp class=modal><div class=modalBox><h3>Help - bot commands (all SIMULATED)</h3><pre>/help  /start
/status
/regime
/signal
/indicators
/fvg
/chart
/projection
/diagnostics
/reset
/start_feed
/stop_feed
/symbol SYM            e.g. /symbol ETH-USD
/pause
/resume
/orders
/order BUY|SELL [lot] [sl] [tp]   e.g. /order BUY 0.01 90 110
/close &lt;ticket|all&gt;
/settings
/test_push
/info
/probe
/webapp
/whoami
JSON relay: {"action":"symbol","symbol":"ETH-USD"}
JSON relay: {"action":"order","side":"BUY","lot":"0.01","sl":"90","tp":"110"}
Only the bound chat (TELEGRAM_CHAT_ID) is answered.
</pre><button onclick="closeModal('modalHelp')">Close</button></div></div>
<script>
let S=null, TF=1, chartType='CANDLES', view='chart', showBB=false, showVol=true, showArc=true, subPanels=[];
let cross={x:null,y:null};
function esc(s){return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;')}
function api(path,opts){return fetch(path,opts).then(r=>r.json())}
function token(){return document.getElementById('token').value}
function isWebApp(){return !!(window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.initData)}
function webAppSend(action,params){
  if(document.getElementById('chkWebApp').checked && isWebApp()){
    try{window.Telegram.WebApp.sendData(JSON.stringify(Object.assign({action:action},params||{}))); document.getElementById('ctlResult').textContent='Sent via Telegram WebApp (web_app_data) - SIMULATED'; return true;}catch(e){console.log(e)}
  }
  return false;
}
function closeModal(id){document.getElementById(id).classList.remove('open')}
function openHelp(){document.getElementById('modalHelp').classList.add('open')}
function openSymbol(){document.getElementById('modalSymbol').classList.add('open'); renderSymbols()}
function renderSymbols(){
  if(!S) return; const q=(document.getElementById('symSearch').value||'').toUpperCase();
  const list=(S.symbols||[]).filter(s=>s.includes(q)).slice(0,200);
  document.getElementById('symList').innerHTML=list.map(s=>'<div class=symItem onclick="pickSymbol(\''+s+'\')">'+s+'</div>').join('')||'<div class=small>No symbols</div>';
}
function pickSymbol(s){closeModal('modalSymbol'); if(webAppSend('symbol',{symbol:s})) return; ctl('symbol',{symbol:s})}
function changeSymbol(){const v=(document.getElementById('symCustom').value||document.getElementById('symSelect').value||'').trim().toUpperCase(); if(!v) return; if(webAppSend('symbol',{symbol:v})) return; ctl('symbol',{symbol:v})}
function openTF(){document.getElementById('modalTF').classList.add('open'); const tfs=[['1m',1],['5m',5],['15m',15],['1h',60],['4h',240],['1d',1440]]; document.getElementById('tfList').innerHTML=tfs.map(t=>'<button onclick="setTF('+t[1]+',\''+t[0]+'\')">'+t[0]+'</button>').join(' ')}
function setTF(m,label){TF=m; document.getElementById('tfLabel').textContent=label; closeModal('modalTF'); render()}
function toggleChartType(){chartType=chartType==='CANDLES'?'LINE':'CANDLES'; document.getElementById('btnChartType').textContent=chartType; render()}
function setView(v){view=v; document.getElementById('viewChart').style.display=v==='chart'?'block':'none'; document.getElementById('viewGrid').style.display=v==='grid'?'block':'none'; document.getElementById('viewRegime').style.display=v==='regime'?'block':'none'; ['btnViewChart','btnViewGrid','btnViewRegime'].forEach(id=>document.getElementById(id).classList.remove('active')); document.getElementById(v==='chart'?'btnViewChart':v==='grid'?'btnViewGrid':'btnViewRegime').classList.add('active')}
function openIndicator(){document.getElementById('modalInd').classList.add('open'); const names=['RSI','CCI','Stochastic','ADX','Momentum','MFI']; document.getElementById('indList').innerHTML=names.map(n=>'<button onclick="addInd(\''+n+'\')">'+n+'</button>').join(' ')}
function addInd(n){if(!subPanels.includes(n)) subPanels.push(n); closeModal('modalInd'); render()}
function toggleFvgPanel(){const el=document.getElementById('fvgList'); el.style.display=el.style.display==='none'?'block':'none'}
function toggleBB(){showBB=!showBB; document.getElementById('btnBB').classList.toggle('active',showBB); render()}
function toggleVol(){showVol=!showVol; document.getElementById('btnVol').classList.toggle('active',showVol); render()}
function toggleArc(){showArc=!showArc; document.getElementById('btnArc').classList.toggle('active',showArc); render()}
function ctl(action,params){
  params=params||{};
  if(webAppSend(action,params)) return Promise.resolve({});
  return api('/api/control',{method:'POST',headers:{'Content-Type':'application/json','X-Dashboard-Token':token()},body:JSON.stringify(Object.assign({action:action,token:token()},params))}).then(r=>{document.getElementById('ctlResult').textContent='['+action+'] '+JSON.stringify(r).slice(0,800); fetchState(); return r}).catch(e=>{document.getElementById('ctlResult').textContent='Control error: '+e});
}
function placeOrder(){
  const p={side:document.getElementById('otSide').value,lot:document.getElementById('otLot').value,sl:document.getElementById('otSL').value,tp:document.getElementById('otTP').value};
  if(webAppSend('order',p)) return; api('/api/control',{method:'POST',headers:{'Content-Type':'application/json','X-Dashboard-Token':token()},body:JSON.stringify(Object.assign({action:'order',token:token()},p))}).then(r=>{document.getElementById('orderResult').textContent='SIMULATED: '+JSON.stringify(r).slice(0,600); fetchState()});
}
function addFvg(){const p={price:document.getElementById('fvgPrice').value,type:document.getElementById('fvgType').value}; ctl('fvg_add',p)}
function openSettings(){
  if(!S) return; document.getElementById('modalSettings').classList.add('open');
  const st=S.settings||{}; const keys=['max','min','Cc','cC','Memory','safetyOffSwitch','StopLoss','TakeProfit','lot','slip','Commssion'];
  document.getElementById('settingsForm').innerHTML=keys.map(k=>'<div class=row><label>'+k+'</label><input id=set_'+k+' value="'+esc(st[k]==null?'':st[k])+'"></div>').join('');
}
function saveSettings(){
  const keys=['max','min','Cc','cC','Memory','safetyOffSwitch','StopLoss','TakeProfit','lot','slip','Commssion']; const p={};
  keys.forEach(k=>{let v=document.getElementById('set_'+k).value; if(v==='true') v=true; else if(v==='false') v=false; p[k]=v});
  if(webAppSend('apply_settings',p)) {closeModal('modalSettings'); return;} ctl('apply_settings',p).then(()=>closeModal('modalSettings'));
}
function aggregate(bars,mins){
  if(mins<=1) return bars; const out=[]; let cur=null;
  bars.forEach((b,i)=>{if(i%mins===0){if(cur) out.push(cur); cur={open:b.open,high:b.high,low:b.low,close:b.close,volume:b.volume,timestamp:b.timestamp}} else if(cur){cur.high=Math.max(cur.high,b.high); cur.low=Math.min(cur.low,b.low); cur.close=b.close; cur.volume+=b.volume}});
  if(cur) out.push(cur); return out;
}
const BB_PERIODS=Array.from({length:58},(_,i)=>i+3); const BB_MULT=2; const BB_UPPER='#00ff88'; const BB_LOWER='#ffffff';
 function bollinger(closes,period){
  period=period||20; const out=[]; for(let i=0;i<closes.length;i++){if(i<period-1){out.push(null); continue} const w=closes.slice(i-period+1,i+1); const m=w.reduce((a,b)=>a+b,0)/period; const sd=Math.sqrt(w.reduce((a,b)=>a+(b-m)*(b-m),0)/period); out.push({mid:m,upper:m+2*sd,lower:m-2*sd})} return out;
}
function bollingerFamily(closes){const fam={}; BB_PERIODS.forEach(p=>{fam[p]=bollinger(closes,p).map(v=>v?{upper:v.upper,lower:v.lower}:null)}); return fam;}
 function render(){
  if(!S) return;
  document.getElementById('symLabel').textContent=S.symbol||'?';
  const cards=[['Symbol',S.symbol],['Price',S.price],['Regime',S.regime],['Tick',S.tick],['m / n', (S.m_count??S.m)+' / '+(S.n_count??S.n)+' @ h='+(S.h||'-')],['Signal',S.signal],['Provider',S.provider],['Bars',S.bars],['Signals',S.signals],['Open simulated orders',(S.orders||[]).length],['Paused',S.paused?'YES':'no']];
  document.getElementById('cards').innerHTML=cards.map(c=>'<div class=card><div class=k>'+c[0]+'</div><div class=v>'+esc(c[1])+'</div></div>').join('');
  const sel=document.getElementById('symSelect'); if(sel.options.length===0){sel.innerHTML=(S.symbols||[]).slice(0,200).map(s=>'<option>'+s+'</option>').join('')}
  document.getElementById('chartHeader').textContent=(S.symbol||'')+'  |  Regime: '+(S.regime||'')+'  |  m/n: '+(S.m_count??S.m)+' / '+(S.n_count??S.n)+'  |  Signal: '+(S.signal||'');
  // Grid
  document.getElementById('gridBody').innerHTML=(S.ohlcv||[]).slice(-60).reverse().map(b=>'<tr><td>'+esc(b.timestamp)+'</td><td>'+b.open+'</td><td>'+b.high+'</td><td>'+b.low+'</td><td>'+b.close+'</td><td>'+b.volume+'</td></tr>').join('');
  // Regime
  document.getElementById('regimeBody').innerHTML=(S.regime_map||[]).slice(-40).map(r=>'<tr><td>'+r.index+'</td><td>'+esc(r.regime)+'</td><td>'+(r.k?'Y':'')+'</td><td>'+(r.l?'Y':'')+'</td><td>'+r.premium+'</td><td>'+r.discount+'</td><td>'+r.hh+'</td><td>'+r.ll+'</td></tr>').join('');
  // Orders
  document.getElementById('ordersBody').innerHTML=(S.orders||[]).map(o=>'<tr><td>#'+o.ticket+'</td><td>'+o.side+'</td><td>'+o.entry+'</td><td>'+o.sl+'</td><td>'+o.tp+'</td><td>'+o.lot+'</td><td>'+(o.pnl==null?'':o.pnl)+'</td><td><button onclick="ctl(\'close\',{ticket:'+o.ticket+'})">Close</button></td></tr>').join('')||'<tr><td colspan=8>No open simulated orders</td></tr>';
  // Projection
  const proj=S.projection||{}; const meta=proj.meta||{}; const path=proj.path||[]; document.getElementById('projMeta').innerHTML='Kind: '+esc(meta.kind||'-')+'<br>Horizon: '+esc(meta.horizon||path.length)+'<br>Price now: '+esc(proj.current_price||S.price)+'<br>Signal: '+esc(proj.signal_level||'')+'<br>Path end: '+(path.length?esc(path[path.length-1].price):'-')+'<br>Trigger: '+esc(proj.trigger||'')+'<br>Computed: '+esc(proj.computed_at||'');
  // FVG
  document.getElementById('fvgList').innerHTML=(S.fvg||[]).map(f=>'<div>'+esc(f.type)+' @ '+esc(f.price)+' <span class=small>('+esc(f.source||'')+')</span></div>').join('')||'<div class=small>No FVG lines</div>';
  // Engine
  const ss=S.signal_status||{}; document.getElementById('enginePanel').innerHTML='KC: '+ss.KC+' &middot; prime: '+ss.prime+' &middot; dime: '+ss.dime+' &middot; mem: '+ss.mem+' &middot; tag: '+ss.tag+' &middot; invert: '+ss.invert+' &middot; safety: '+ss.safety+'<br>on_track: '+ss.on_track_runs+' &middot; on_stand: '+ss.on_stand_runs+' &middot; trailing: '+(ss.trailing_stop_active?'active '+ss.trailing_stop_price:'-')+'<br>provider: '+esc(S.provider)+' &middot; volume: '+esc(ss.volume||'')+' &middot; updated: '+esc(S.updated);
  document.getElementById('botLog').innerHTML=(S.bot_log||[]).slice(-20).reverse().map(e=>'<div class=small>'+esc(e.ts)+' ['+esc(e.source)+'] '+esc(e.text)+' '+esc(e.result||'')+'</div>').join('')||'<div class=small>No bot relay activity yet. Send /help to the bot.</div>';
  document.getElementById('toastStack').innerHTML=(S.recent||[]).slice(-20).reverse().map(t=>'<div class=toast>'+esc(JSON.stringify(t))+'</div>').join('');
  drawChart(); drawSubPanels();
}
function drawChart(){
  const cv=document.getElementById('chartCanvas'); const ctx=cv.getContext('2d'); ctx.clearRect(0,0,cv.width,cv.height);
  let bars=aggregate(S.ohlcv||[],TF); if(!bars.length){ctx.fillStyle='#aaccff'; ctx.fillText('Waiting for OHLCV...',20,40); return}
  let prices=[]; bars.forEach(b=>{prices.push(b.high,b.low)}); (S.fvg||[]).forEach(f=>prices.push(parseFloat(f.price))); if(showArc && S.projection && S.projection.path) S.projection.path.forEach(p=>prices.push(parseFloat(p.price))); if(showBB){const _fam=bollingerFamily(bars.map(b=>b.close)); BB_PERIODS.forEach(p=>{_fam[p].forEach(v=>{if(v){prices.push(v.upper,v.lower)}})})}
  let mn=Math.min.apply(null,prices), mx=Math.max.apply(null,prices); if(mx===mn){mx=mn+1} const pad=(mx-mn)*0.08; mn-=pad; mx+=pad;
  const W=cv.width, H=cv.height, volH=showVol?50:0, plotH=H-volH-10;
  function y(p){return 10+(mx-p)/(mx-mn)*plotH}
  function x(i){return (i+0.5)/Math.max(bars.length,1)*W}
  // grid
  ctx.strokeStyle='#1a2440'; ctx.beginPath(); for(let i=0;i<5;i++){const yy=10+i*plotH/4; ctx.moveTo(0,yy); ctx.lineTo(W,yy)} ctx.stroke();
  // volume
  if(showVol){let mv=Math.max.apply(null,bars.map(b=>b.volume||0))||1; bars.forEach((b,i)=>{ctx.fillStyle=b.close>=b.open?'#0000ff':'#ff0000'; const h=(b.volume||0)/mv*volH; ctx.fillRect(x(i)-W/bars.length*0.4,H-volH,h,W/bars.length*0.8)})}
  // Bollinger
  if(showBB){const fam=bollingerFamily(bars.map(b=>b.close)); ctx.setLineDash([]); ctx.lineWidth=1; BB_PERIODS.forEach(p=>{const s=fam[p]; ctx.strokeStyle=BB_UPPER; ctx.globalAlpha=0.35; ctx.beginPath(); let started=false; s.forEach((v,i)=>{if(!v) return; const yy=y(v.upper); if(!started){ctx.moveTo(x(i),yy); started=true} else ctx.lineTo(x(i),yy)}); ctx.stroke(); ctx.strokeStyle=BB_LOWER; ctx.beginPath(); started=false; s.forEach((v,i)=>{if(!v) return; const yy=y(v.lower); if(!started){ctx.moveTo(x(i),yy); started=true} else ctx.lineTo(x(i),yy)}); ctx.stroke()}); ctx.globalAlpha=1}
  // candles / line
  bars.forEach((b,i)=>{const cx=x(i), bw=Math.max(2,W/bars.length*0.7);
    if(chartType==='LINE'){ctx.strokeStyle='#44ddff'; ctx.beginPath(); if(i>0) ctx.moveTo(x(i-1),y(bars[i-1].close)); else ctx.moveTo(cx,y(b.close)); ctx.lineTo(cx,y(b.close)); ctx.stroke(); return}
    ctx.strokeStyle=b.close>=b.open?'#0000ff':'#ff0000'; ctx.fillStyle=ctx.strokeStyle; ctx.beginPath(); ctx.moveTo(cx,y(b.high)); ctx.lineTo(cx,y(b.low)); ctx.stroke(); ctx.fillRect(cx-bw/2,y(Math.max(b.open,b.close)),bw,Math.max(1,Math.abs(y(b.open)-y(b.close))))});
  // FVG
  (S.fvg||[]).forEach(f=>{const p=parseFloat(f.price); ctx.strokeStyle=(f.type==='top'?'#4488ff':'#ff4466'); ctx.setLineDash([6,4]); ctx.beginPath(); ctx.moveTo(0,y(p)); ctx.lineTo(W,y(p)); ctx.stroke(); ctx.setLineDash([])});
  // Arc projection
  if(showArc && S.projection && S.projection.path && S.projection.path.length){ctx.strokeStyle='#aa66ff'; ctx.setLineDash([5,4]); ctx.beginPath(); const startX=x(bars.length-1); const lastP=parseFloat(bars[bars.length-1].close); ctx.moveTo(startX,y(lastP)); S.projection.path.forEach((pt,i)=>{ctx.lineTo(startX+(i+1)/S.projection.path.length*W*0.35, y(parseFloat(pt.price)))}); ctx.stroke(); ctx.setLineDash([])}
  // crosshair
  if(cross.x!=null){ctx.strokeStyle='#6688aa'; ctx.setLineDash([3,3]); ctx.beginPath(); ctx.moveTo(cross.x,0); ctx.lineTo(cross.x,H); ctx.moveTo(0,cross.y); ctx.lineTo(W,cross.y); ctx.stroke(); ctx.setLineDash([])}
}
function drawSubPanels(){
  const stack=document.getElementById('subPanelStack'); stack.innerHTML='';
  subPanels.forEach(name=>{const div=document.createElement('div'); div.className='panel'; div.innerHTML='<b>'+name+'</b> <button onclick="subPanels=subPanels.filter(x=>x!==\''+name+'\');render()">Remove</button><canvas width=900 height=90></canvas>'; stack.appendChild(div); const cv=div.querySelector('canvas'); const ctx=cv.getContext('2d'); const series=(S.indicators||{})[name]||[]; if(!series.length) return; const mn=Math.min.apply(null,series), mx=Math.max.apply(null,series)||mn+1; ctx.strokeStyle='#44ffcc'; ctx.beginPath(); series.forEach((v,i)=>{const xx=i/Math.max(series.length-1,1)*cv.width; const yy=10+(mx-v)/(mx-mn)*70; if(i===0) ctx.moveTo(xx,yy); else ctx.lineTo(xx,yy)}); ctx.stroke()});
}
document.getElementById('chartCanvas').addEventListener('mousemove',e=>{const r=e.target.getBoundingClientRect(); cross.x=(e.clientX-r.left)/r.width*900; cross.y=(e.clientY-r.top)/r.height*320; const bars=aggregate(S?S.ohlcv||[]:[],TF); const idx=Math.floor(cross.x/900*bars.length); const b=bars[idx]; document.getElementById('crosshairReadout').textContent=b?('OHLC: '+b.open+' / '+b.high+' / '+b.low+' / '+b.close+'  Vol: '+b.volume):'Hover chart'; drawChart()});
function fetchState(){return api('/api/state').then(s=>{S=s; render()}).catch(e=>{document.getElementById('connBadge').textContent='state fetch failed: '+e})}
if(isWebApp()){document.getElementById('webappNote').textContent='Telegram WebApp detected (initData present). Tick Send via Telegram WebApp to route commands as web_app_data.'; document.getElementById('chkWebApp').checked=true}
fetchState(); setInterval(fetchState,5000);
</script>
"""

class _H(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return
    def _send_json(self, code, payload):
        body = json.dumps(payload, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def _read_json(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except Exception:
            n = 0
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode() or "{}")
        except Exception:
            return {}
    def _check_control_auth(self, body):
        if not CONTROLS_ENABLED:
            return False
        import hmac
        tok = str(body.get("token") or self.headers.get("X-Dashboard-Token") or "")
        if not DASHBOARD_TOKEN:
            return False
        return hmac.compare_digest(tok, DASHBOARD_TOKEN)
    def do_GET(self):
        path = self.path.split("?")[0]
        try:
            if path == "/":
                body = HTML.encode()
                self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
            if path == "/health":
                self._send_json(200, {"ok": True, "dashboard": "twa-like", "simulated": True, "bot_relay": "getUpdates-polling"}); return
            if path == "/api/state":
                self._send_json(200, _state()); return
            if path == "/toasts":
                self._send_json(200, {"toasts": _toast_list(), "count": len(_toast_list()), "simulated": True}); return
            if path == "/signals":
                st = _state(); self._send_json(200, {"signals": (st.get("signal_status") or {}), "recent": st.get("recent"), "simulated": True}); return
            if path == "/ohlcv":
                self._send_json(200, {"ohlcv": _ohlcv_list(200), "simulated": True}); return
            if path == "/bollinger":
                closes = [r["close"] for r in _ohlcv_list(200)]
                self._send_json(200, {"periods": list(BOLLINGER_PERIODS), "mult": BOLLINGER_MULT,
                                      "upper_color": BOLLINGER_UPPER_COLOR, "lower_color": BOLLINGER_LOWER_COLOR,
                                      "closes": closes, "family": _bollinger_family(closes), "simulated": True}); return
            if path == "/fvg":
                self._send_json(200, {"fvg": _fvg_list(), "simulated": True}); return
            if path == "/indicators":
                from urllib.parse import urlparse, parse_qs
                qs = parse_qs(urlparse(self.path).query); name = (qs.get("name") or ["RSI"])[0]
                series = []
                try:
                    if ENGINE is not None:
                        series = ENGINE.get_indicator_series(name, 80)
                except Exception:
                    pass
                self._send_json(200, {"name": name, "series": series, "simulated": True}); return
            if path == "/regime-map":
                st = _state(); self._send_json(200, {"regime_map": st.get("regime_map"), "simulated": True}); return
            if path == "/miniapp-state":
                self._send_json(200, _state()); return
            if path == "/log":
                self._send_json(200, {"log": _log_list(), "simulated": True}); return
            if path == "/status":
                self._send_json(200, _do_control("status", {})); return
            if path == "/orders":
                self._send_json(200, _do_control("orders", {})); return
            if path == "/settings":
                self._send_json(200, _do_control("settings", {})); return
            if path == "/projection":
                # FIX: GET is read-only. It must not force a recompute of
                # the projection - that is POST /projection/refresh's job.
                # get_projection() only computes when no path exists yet.
                try:
                    if ENGINE is not None:
                        proj = dict(ENGINE.get_projection())
                        proj["simulated"] = True
                        self._send_json(200, proj); return
                except Exception:
                    pass
                self._send_json(200, _do_control("projection", {})); return
            if path == "/diagnostics":
                st = _state(); self._send_json(200, {"diagnostics": st.get("signal_status"), "symbol": st.get("symbol"), "price": st.get("price"), "provider": st.get("provider"), "simulated": True}); return
            if path == "/handshake":
                self._send_json(200, {"ok": True, "simulated": True, "dashboard": "twa-like", "bot_relay": "getUpdates-polling"}); return
            self._send_json(404, {"error": "not_found", "path": path})
        except Exception as e:
            self._send_json(500, {"error": str(e)})
    def do_POST(self):
        path = self.path.split("?")[0]
        body = self._read_json()
        try:
            if path == "/api/control":
                if not self._check_control_auth(body):
                    self._send_json(403, {"error": "controls_disabled_or_bad_token", "hint": "Set ENABLE_DASHBOARD_CONTROLS=1 and DASHBOARD_TOKEN, then send token in body or X-Dashboard-Token header."}); return
                action = body.get("action", "")
                params = {k: v for k, v in body.items() if k not in ("action", "token")}
                self._send_json(200, _do_control(action, params)); return
            if path == "/projection/refresh":
                if not self._check_control_auth(body):
                    self._send_json(403, {"error": "controls_disabled_or_bad_token"}); return
                self._send_json(200, _do_control("projection", {})); return
            if path == "/symbol":
                if not self._check_control_auth(body):
                    self._send_json(403, {"error": "controls_disabled_or_bad_token"}); return
                self._send_json(200, _do_control("symbol", body)); return
            if path in ("/orders", "/order"):
                if not self._check_control_auth(body):
                    self._send_json(403, {"error": "controls_disabled_or_bad_token"}); return
                self._send_json(200, _do_control("order", body)); return
            self._send_json(404, {"error": "not_found", "path": path})
        except Exception as e:
            self._send_json(500, {"error": str(e)})
    def do_OPTIONS(self):
        self.send_response(200); self.send_header("Access-Control-Allow-Origin", "*"); self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS"); self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Dashboard-Token"); self.end_headers()

def start(engine, port=8080, controls=False, token=""):
    global ENGINE, CONTROLS_ENABLED, DASHBOARD_TOKEN, SYMBOL_MAP, SYMBOL
    ENGINE = engine
    CONTROLS_ENABLED = bool(controls)
    DASHBOARD_TOKEN = str(token or "")
    try:
        import __main__ as _m
        SYMBOL_MAP = getattr(_m, "SYMBOL_MAP", {}) or {}
        SYMBOL = getattr(_m, "SYMBOL", "BTC-USD")
    except Exception:
        pass
    server = ThreadingHTTPServer(("127.0.0.1", int(port)), _H)
    t = threading.Thread(target=server.serve_forever, name="aei-dashboard", daemon=True)
    t.start()
    return server
