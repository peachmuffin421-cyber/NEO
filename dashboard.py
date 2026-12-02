"""Local dashboard / TWA-like client (dashboard.py).

- Binds 127.0.0.1 only. Viewed via Cloud Shell Web Preview.
- Two input paths, one handler (main._execute_control):
  Path A (inside client side): this page POST /api/control -> shared handler.
  Path B (bot): Telegram message / callback / WebApp.sendData -> getUpdates
    polling in main.py -> same shared handler -> push reply to same chat.
  When opened inside Telegram as a WebApp, the "Send via Telegram WebApp"
  button uses Telegram.WebApp.sendData() so the command arrives as
  web_app_data. When opened in Cloud Shell preview, use the normal buttons.
- Execution is SIMULATED: no broker. Orders live only in engine memory.
  Every order UI element, log line and Telegram push says SIMULATED.
- Chart: candlesticks from engine OHLCV (bullish blue / bearish red, MQL4
  parity), dashed purple projection path, FVG horizontal lines.
"""
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime

ENGINE = None
CONTROLS_ENABLED = False
DASHBOARD_TOKEN = ""
PAUSED = {"paused": False}
SYMBOL_MAP = {}

HTML = """<!doctype html><meta charset=utf-8><meta name=viewport content=width=device-width,initial-scale=1>
<title>AE EA - TWA-like dashboard (SIMULATED)</title>
<style>
body{font-family:system-ui,sans-serif;background:#050510;color:#e6e9f0;margin:0;padding:12px}
h1{font-size:18px;margin:0 0 4px}.sub{color:#8b93a7;font-size:12px;margin-bottom:10px}
.badge{display:inline-block;border-radius:99px;padding:2px 10px;font-size:11px;margin-right:6px}
.sim{background:#3a2a12;color:#f0b35e}.bot{background:#122a1d;color:#7ee2a8}.paused{background:#3a1212;color:#f07171}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:8px;margin-bottom:10px}
.card{background:#151a26;border:1px solid #232a3d;border-radius:10px;padding:10px}
.card .k{color:#8b93a7;font-size:11px;text-transform:uppercase}.card .v{font-size:20px;margin-top:2px}
.panel{background:#151a26;border:1px solid #232a3d;border-radius:10px;padding:10px;margin-bottom:10px}
canvas{width:100%;height:280px;background:#0b0e14;border:1px solid #232a3d;border-radius:10px}
table{width:100%;border-collapse:collapse;font-size:12px}td,th{border-bottom:1px solid #232a3d;padding:5px 6px;text-align:left}th{color:#8b93a7}
input,select{background:#0b0e14;color:#e6e9f0;border:1px solid #232a3d;border-radius:6px;padding:6px;margin:2px}
button{background:#1d2b4a;color:#e6e9f0;border:1px solid #2a3a5f;border-radius:6px;padding:6px 10px;margin:2px;cursor:pointer}
button.danger{background:#3a1a1a}
.small{font-size:12px;color:#8b93a7}
</style>
<h1>AE EA &mdash; TWA-like dashboard <span class=badge sim>SIMULATED &middot; NO BROKER</span><span class=badge bot id=botBadge>Bot relay: polling</span><span class=badge paused id=pausedBadge style="display:none">PAUSED</span></h1>
<div class=sub id=webappNote>Inside client side + bot input both feed the same engine handler. Orders are simulated only. Auto-refresh 5s.</div>
<div class=grid id=cards></div>
<div class=panel id=controls style="display:none">
<b>Controls (loopback, token required)</b><br>
<label>Token <input id=token type=password placeholder="DASHBOARD_TOKEN"></label>
<label>Symbol <select id=sym></select> <input id=symCustom placeholder="or type e.g. SOL-USD"></label>
<button onclick="ctl('symbol')">Switch symbol</button>
<button onclick="ctl('pause')">Pause feed</button>
<button onclick="ctl('resume')">Resume feed</button>
<button onclick="ctl('projection')">Refresh projection</button>
<button onclick="ctl('test_push')">Send test push</button>
<button id=webappBtn style="display:none" onclick="sendViaWebApp()">Send last command via Telegram WebApp</button>
<div id=ctlResult class=small style="margin-top:6px"></div>
</div>
<div class=panel id=orderPanel style="display:none">
<b>Order ticket &mdash; SIMULATED (no broker)</b><br>
<label>Side <select id=ordSide><option>BUY</option><option>SELL</option></select></label>
<label>Lot <input id=ordLot value="0.01" size=6></label>
<label>SL <input id=ordSL value="0" size=8></label>
<label>TP <input id=ordTP value="0" size=8></label>
<button onclick="placeOrder()">Place SIMULATED order</button>
<label>Ticket <input id=closeTicket size=6 placeholder="ticket"></label>
<button onclick="closeOrder()">Close ticket</button>
<button class=danger onclick="ctl('close',{all:true})">Close ALL simulated</button>
<div class=small>SL/TP are price levels stored on the simulated order. No real fill, no real account.</div>
</div>
<div class=panel id=settingsPanel style="display:none">
<b>Settings</b> <span class=small id=settingsView></span><br>
<label>StopLoss <input id=setSL size=8></label><label>TakeProfit <input id=setTP size=8></label><label>Lot <input id=setLot size=6></label>
<button onclick="applySettings()">Apply settings</button>
</div>
<canvas id=chart width=900 height=280></canvas>
<div class=small id=chartInfo>Crosshair: move mouse over chart. Blue = bullish candle, Red = bearish. Dashed purple = projection. Blue/red horizontal = FVG lines.</div>
<div class=panel><b>Open SIMULATED orders</b><table><thead><tr><th>Ticket</th><th>Side</th><th>Entry</th><th>SL</th><th>TP</th><th>Lot</th><th>PnL (sim)</th><th>Opened</th><th></th></tr></thead><tbody id=orders></tbody></table></div>
<div class=panel><b>Projection</b><div id=proj class=small></div><b>Engine</b><div id=engine class=small></div></div>
<div class=panel><b>Bot relay log</b> <span class=small>Commands received via Telegram (getUpdates) + dashboard, same handler.</span><table><thead><tr><th>Time</th><th>Source</th><th>Text</th><th>Result</th></tr></thead><tbody id=botlog></tbody></table></div>
<div class=panel><b>Recent signals / executions (SIMULATED)</b><table><thead><tr><th>Tick</th><th>Kind</th><th>Detail</th><th>Price</th></tr></thead><tbody id=rows></tbody></table></div>
<script>
let IV=5, LAST=null, LAST_CMD=null;
function tok(){const t=document.getElementById('token').value; if(t) localStorage.setItem('dash_token',t); return t;}
async function ctl(action,extra){
  const sym=document.getElementById('symCustom').value.trim()||document.getElementById('sym').value;
  const body=Object.assign({action,token:tok(),symbol:sym},extra||{});
  LAST_CMD=body;
  const r=await fetch('/api/control',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const j=await r.json(); document.getElementById('ctlResult').textContent=JSON.stringify(j); tick();
}
async function placeOrder(){
  await ctl('order',{side:document.getElementById('ordSide').value,lot:document.getElementById('ordLot').value,sl:document.getElementById('ordSL').value,tp:document.getElementById('ordTP').value});
}
async function closeOrder(){
  const t=document.getElementById('closeTicket').value.trim(); if(!t) return;
  await ctl('close',{ticket:t});
}
async function applySettings(){
  await ctl('apply_settings',{settings:{StopLoss:document.getElementById('setSL').value,TakeProfit:document.getElementById('setTP').value,lot:document.getElementById('setLot').value}});
}
function sendViaWebApp(){
  try{ if(window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.sendData){ window.Telegram.WebApp.sendData(JSON.stringify(LAST_CMD||{action:'status'})); document.getElementById('ctlResult').textContent='Sent via Telegram.WebApp.sendData (arrives as web_app_data)'; } }catch(e){ document.getElementById('ctlResult').textContent='WebApp sendData failed: '+e; }
}
let mouseX=-1, mouseY=-1;
document.getElementById('chart').addEventListener('mousemove',e=>{const r=e.target.getBoundingClientRect(); mouseX=e.clientX-r.left; mouseY=e.clientY-r.top;});
async function tick(){
  try{
    const s=await (await fetch('/api/state')).json(); LAST=s;
    const c=(k,v)=>`<div class=card><div class=k>${k}</div><div class=v>${v}</div></div>`;
    document.getElementById('cards').innerHTML=c('Symbol',s.symbol)+c('Price',s.price)+c('Regime',s.regime)+c('Tick',s.tick)+c('m / n',(s.m??'-')+' / '+(s.n??'-'))+c('Signal',s.signal)+c('Provider',s.provider||'-')+c('Bars',s.bars)+c('Signals',s.signals)+c('Open SIM orders',(s.orders||[]).length)+c('Updated',s.updated||'-');
    document.getElementById('pausedBadge').style.display=s.paused?'inline-block':'none';
    if(s.controls){
      document.getElementById('controls').style.display='block'; document.getElementById('orderPanel').style.display='block'; document.getElementById('settingsPanel').style.display='block';
      const sel=document.getElementById('sym');
      if(!sel.options.length){(s.symbols||[]).forEach(x=>{const o=document.createElement('option');o.value=x;o.textContent=x;sel.appendChild(o);});}
      if(s.settings){ document.getElementById('settingsView').textContent=JSON.stringify(s.settings); document.getElementById('setSL').value=s.settings.StopLoss||''; document.getElementById('setTP').value=s.settings.TakeProfit||''; document.getElementById('setLot').value=s.settings.lot||''; }
    }
    document.getElementById('orders').innerHTML=(s.orders||[]).map(o=>`<tr><td>${o.ticket}</td><td>${o.side}</td><td>${o.entry}</td><td>${o.sl}</td><td>${o.tp}</td><td>${o.lot}</td><td>${o.pnl}</td><td>${o.opened_at||''}</td><td><button onclick="ctl('close',{ticket:${o.ticket}})">Close</button></td></tr>`).join('')||'<tr><td colspan=9>No open SIMULATED orders</td></tr>';
    document.getElementById('proj').textContent='path='+(s.projection&&s.projection.path?s.projection.path.length:0)+' meta='+JSON.stringify(s.projection&&s.projection.meta||{});
    document.getElementById('engine').textContent='m/n='+(s.m??'')+'/'+(s.n??'')+' signal='+s.signal+' FVG='+(s.fvg?JSON.stringify(s.fvg):'');
    document.getElementById('botlog').innerHTML=(s.bot_log||[]).slice(-20).reverse().map(r=>`<tr><td>${r.ts||''}</td><td>${r.source||''}</td><td>${r.text||''}</td><td>${r.result||''}</td></tr>`).join('')||'<tr><td colspan=4>No bot commands yet - send /help to the bot in Telegram.</td></tr>';
    document.getElementById('rows').innerHTML=(s.recent||[]).slice(-20).reverse().map(r=>`<tr><td>${r.tick??''}</td><td>${r.kind??''}</td><td>${(r.event||r.type||r.sub||'')+' '+(r.reason||'')}</td><td>${r.price??''}</td></tr>`).join('')||'<tr><td colspan=4>No signals yet</td></tr>';
    // Candlestick chart
    const cv=document.getElementById('chart'),ctx=cv.getContext('2d'),bars=s.ohlcv||[];
    ctx.clearRect(0,0,cv.width,cv.height);
    if(bars.length>1){
      let mn=Infinity,mx=-Infinity; bars.forEach(b=>{mn=Math.min(mn,b.low);mx=Math.max(mx,b.high);}); (s.projection&&s.projection.path||[]).forEach(p=>{const v=parseFloat(p.price); if(!isNaN(v)){mn=Math.min(mn,v);mx=Math.max(mx,v);}});
      const W=cv.width,H=cv.height, y=v=>H-((v-mn)/((mx-mn)||1))*(H-20)-10, bw=W/(bars.length+Math.max(20,(s.projection&&s.projection.path||[]).length));
      bars.forEach((b,i)=>{const x=i*bw+bw/2, up=b.close>=b.open; ctx.strokeStyle=up?'#0000ff':'#ff0000'; ctx.fillStyle=up?'#0000ff':'#ff0000'; ctx.beginPath(); ctx.moveTo(x,y(b.high)); ctx.lineTo(x,y(b.low)); ctx.stroke(); const top=y(Math.max(b.open,b.close)), bot=y(Math.min(b.open,b.close)); ctx.fillRect(x-bw*0.35,top,bw*0.7,Math.max(1,bot-top));});
      // projection dashed purple
      const proj=s.projection&&s.projection.path||[];
      if(proj.length){ ctx.strokeStyle='#a855f7'; ctx.setLineDash([6,4]); ctx.beginPath(); proj.forEach((p,i)=>{const x=(bars.length+i)*bw+bw/2, yy=y(parseFloat(p.price)); i?ctx.lineTo(x,yy):ctx.moveTo(x,yy);}); ctx.stroke(); ctx.setLineDash([]); ctx.fillStyle='#a855f7'; ctx.fillText('projection (sim)',8,14); }
      // FVG lines
      (s.fvg&&s.fvg.lines||[]).forEach((v,i)=>{const fv=parseFloat(v); if(isNaN(fv))return; ctx.strokeStyle=i%2?'#ff0000':'#0000ff'; ctx.beginPath(); ctx.moveTo(0,y(fv)); ctx.lineTo(W,y(fv)); ctx.stroke();});
      if(mouseX>=0){ ctx.strokeStyle='#8b93a7'; ctx.beginPath(); ctx.moveTo(mouseX,0); ctx.lineTo(mouseX,H); ctx.stroke(); const idx=Math.floor(mouseX/bw); if(bars[idx]){ ctx.fillStyle='#e6e9f0'; ctx.fillText('bar '+idx+' O '+bars[idx].open+' H '+bars[idx].high+' L '+bars[idx].low+' C '+bars[idx].close,8,28); } }
    } else { ctx.fillStyle='#8b93a7'; ctx.fillText('Waiting for OHLCV...',8,20); }
  }catch(e){ document.getElementById('rows').innerHTML='<tr><td colspan=4>Engine not responding yet - is main.py running?</td></tr>'; }
}
document.addEventListener('DOMContentLoaded',()=>{document.getElementById('token').value=localStorage.getItem('dash_token')||''; try{ if(window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.initData){ document.getElementById('webappNote').textContent='Opened inside Telegram WebApp (initData present). Use Send via Telegram WebApp, or send commands directly to the bot - both arrive via the bot relay.'; document.getElementById('webappBtn').style.display='inline-block'; } }catch(e){} });
tick(); setInterval(tick,IV*1000);
</script>"""

def _state():
    eng = ENGINE
    if eng is None: return {"error": "engine not started"}
    st = eng.state
    try: idx = st.Z - (st.y + 1)
    except Exception: idx = -1
    regime = st.Regime[idx] if 0 <= idx < len(st.Regime) else "Unknown"
    hist = []
    try: hist = [float(p.close) for p in list(eng.price_history)[-200:]]
    except Exception: pass
    ohlcv = []
    try:
        for b in list(getattr(eng, "ohlcv_history", []))[-120:]:
            ohlcv.append({"open": float(b.get("open", 0)), "high": float(b.get("high", 0)), "low": float(b.get("low", 0)), "close": float(b.get("close", 0)), "volume": float(b.get("volume", 0) or 0), "timestamp": str(b.get("timestamp", ""))})
    except Exception: pass
    recent = []
    try: recent = [{"kind": "signal", "tick": getattr(x, "tick", None), "price": str(getattr(x, "price", "")), "type": str(getattr(x, "type", ""))} for x in list(getattr(st, "signal_history", []))[-20:]]
    except Exception: pass
    try: recent += [{"kind": e.get("kind", ""), "tick": e.get("tick", ""), "price": str(e.get("price", "")), "event": e.get("event", ""), "reason": e.get("reason", ""), "sub": e.get("sub", "")} for e in list(_TOAST_BUFFER)[-20:]] if "_TOAST_BUFFER" in globals() else []
    except Exception: pass
    orders = []
    try: orders = eng.list_orders()
    except Exception: pass
    settings = {}
    try: settings = eng.get_settings()
    except Exception: pass
    proj = {"path": [], "meta": {}}
    try:
        proj = {"path": [{"step": p.get("step"), "price": str(p.get("price"))} for p in list(getattr(st, "projection_path", []) or [])], "meta": getattr(st, "projection_meta", {}) or {}}
    except Exception: pass
    fvg = {"count": 0, "lines": []}
    try: fvg = {"count": int(getattr(st, "FVG", 0) or 0), "lines": [str(x) for x in list(getattr(st, "BL", []) or [])]}
    except Exception: pass
    bot_log = []
    try:
        import __main__ as _m
        bot_log = [dict(x) for x in list(getattr(_m, "_BOT_COMMAND_LOG", []) or [])]
    except Exception: pass
    return {"symbol": globals().get("SYMBOL", "?"), "price": str(getattr(st, "price", "")), "regime": str(regime),
            "tick": int(getattr(st, "tick", 0)), "provider": str(getattr(st, "last_provider", "")),
            "bars": int(getattr(st, "bar_close_count", 0)), "signals": len(getattr(st, "signal_history", [])),
            "history": hist, "ohlcv": ohlcv, "projection": proj, "orders": orders, "settings": settings, "fvg": fvg,
            "m": int(getattr(st, "authoritative_m", 0) or 0), "n": int(getattr(st, "authoritative_n", 0) or 0),
            "signal": str(getattr(st, "signal", "")), "recent": recent, "updated": datetime.now().isoformat(timespec="seconds"),
            "controls": CONTROLS_ENABLED, "paused": PAUSED["paused"], "simulated": True, "bot_log": bot_log,
            "symbols": sorted(list(SYMBOL_MAP.keys()))[:120] if SYMBOL_MAP else ["BTC-USD","ETH-USD","SOL-USD","XRP-USD","ADA-USD","DOGE-USD","LTC-USD","LINK-USD","AAPL","GC=F"]}

class _H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, body, ctype):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b))); self.send_header("Cache-Control", "no-store")
        self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path in ("/", "/index.html"): self._send(200, HTML, "text/html; charset=utf-8")
        elif self.path == "/api/state": self._send(200, json.dumps(_state(), default=str), "application/json")
        elif self.path == "/health": self._send(200, '{"ok":true,"dashboard":"twa-like","host":"127.0.0.1","simulated":true,"bot_relay":"getUpdates-polling"}', "application/json")
        else: self._send(404, '{"error":"not found"}', "application/json")
    def do_POST(self):
        if self.path != "/api/control":
            self._send(405, '{"error":"POST not allowed"}', "application/json"); return
        if not CONTROLS_ENABLED:
            self._send(403, '{"error":"controls_disabled","detail":"Set ENABLE_DASHBOARD_CONTROLS=1 and DASHBOARD_TOKEN"}', "application/json"); return
        try: body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0) or 0) or b"{}")
        except Exception: body = {}
        import hmac as _hmac
        tok = str(body.get("token") or self.headers.get("X-Dashboard-Token") or "")
        if not DASHBOARD_TOKEN or not _hmac.compare_digest(tok, DASHBOARD_TOKEN):
            self._send(403, '{"error":"bad_token"}', "application/json"); return
        action = str(body.get("action") or "")
        eng = ENGINE
        if eng is None: self._send(500, '{"error":"engine not started"}', "application/json"); return
        try:
            # Shared handler in main.py is authoritative; fall back to local dispatch if main was not used.
            try:
                import __main__ as _m
                if hasattr(_m, "_execute_control"):
                    out = _m._execute_control(action, body, source="dashboard", engine=eng)
                    self._send(200, json.dumps(out, default=str), "application/json"); return
            except Exception: pass
            if action == "pause": PAUSED["paused"] = True; out = {"ok": True, "paused": True}
            elif action == "resume": PAUSED["paused"] = False; out = {"ok": True, "paused": False}
            elif action == "symbol": out = eng.change_symbol(str(body.get("symbol") or "").strip().upper())
            elif action == "projection": eng._project_arc_length(trigger="manual_refresh"); out = {"ok": True, "trigger": "manual_refresh"}
            elif action == "test_push":
                import __main__ as _m2; _m2._emit_toast("signal", {"type": "BUY", "price": str(eng.state.price), "m": 0, "n": 0, "h": 0, "regime": "test", "tick": eng.state.tick}); out = {"ok": True}
            elif action == "order": out = eng.place_order(str(body.get("side") or "BUY").upper(), __import__("decimal").Decimal(str(body.get("lot") or "0.01")), __import__("decimal").Decimal(str(body.get("sl") or "0")), __import__("decimal").Decimal(str(body.get("tp") or "0")))
            elif action == "close": out = eng.close_order(all=True) if body.get("all") else eng.close_order(ticket=int(body.get("ticket")))
            elif action == "apply_settings": out = eng.apply_settings(dict(body.get("settings") or body))
            else: out = {"error": "unknown_action", "action": action}
        except Exception as e: out = {"error": str(e)}
        self._send(200, json.dumps(out, default=str), "application/json")
    def do_PUT(self): self._send(405, '{"error":"read-only"}', "application/json")
    do_DELETE = do_PUT; do_PATCH = do_PUT

def start(engine, port=8080, controls=False, token=""):
    global ENGINE, CONTROLS_ENABLED, DASHBOARD_TOKEN, SYMBOL_MAP; ENGINE = engine; CONTROLS_ENABLED = bool(controls); DASHBOARD_TOKEN = str(token or "")
    try:
        import __main__ as m
        globals()["_TOAST_BUFFER"] = getattr(m, "_TOAST_BUFFER", [])
        globals()["SYMBOL"] = getattr(m, "SYMBOL", "?")
        globals()["SYMBOL_MAP"] = getattr(m, "SYMBOL_MAP", {})
    except Exception: pass
    srv = ThreadingHTTPServer(("127.0.0.1", int(port)), _H)
    threading.Thread(target=srv.serve_forever, name="aei-dashboard", daemon=True).start()
    return srv
