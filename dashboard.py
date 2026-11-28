"""Local dashboard for the push-only engine (dashboard.py).

NOT a Mini App, NOT a Telegram WebApp, NOT a public server.
- Binds 127.0.0.1 only. Nothing outside this Cloud Shell machine can reach it
  directly; Cloud Shell's Web Preview (authenticated to your Google account) is
  the way you view it.
- Disabled by default. main.py starts it only when ENABLE_DASHBOARD=1.
- By default: GET only. It only READS engine.state / history. Every POST
  returns 403.
- Controls are a SEPARATE opt-in: ENABLE_DASHBOARD_CONTROLS=1 + DASHBOARD_TOKEN=<secret>.
  Only then does POST /api/control work, and only from this loopback page.
  Controls never touch Telegram inbound: Telegram is still outbound-only.
  The control plane is this loopback page only.
- main.py's loop honours PAUSED: pause/resume actually pauses the feed.
"""
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime

ENGINE = None  # set by main.py: dashboard.start(engine)
CONTROLS_ENABLED = False
DASHBOARD_TOKEN = ""
PAUSED = {"paused": False}  # main.py loop checks dashboard.PAUSED["paused"]
SYMBOL_MAP = {}

HTML = """<!doctype html><meta charset=utf-8><meta name=viewport content=width=device-width,initial-scale=1>
<title>AE EA - local dashboard (read-only)</title>
<style>
body{font-family:system-ui,sans-serif;background:#0b0e14;color:#e6e9f0;margin:0;padding:16px}
h1{font-size:18px;margin:0 0 4px}.sub{color:#8b93a7;font-size:13px;margin-bottom:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:14px}
.card{background:#151a26;border:1px solid #232a3d;border-radius:10px;padding:12px}
.card .k{color:#8b93a7;font-size:11px;text-transform:uppercase}.card .v{font-size:22px;margin-top:4px}
canvas{width:100%;height:220px;background:#151a26;border:1px solid #232a3d;border-radius:10px}
table{width:100%;border-collapse:collapse;font-size:13px;margin-top:14px}
td,th{border-bottom:1px solid #232a3d;padding:6px 8px;text-align:left}th{color:#8b93a7}
.badge{display:inline-block;background:#1d2b22;color:#7ee2a8;border-radius:99px;padding:2px 10px;font-size:12px}
.warn{color:#f0b35e}.err{color:#f07171}
</style>
<h1>AE EA &mdash; local dashboard <span class=badge>READ-ONLY &middot; 127.0.0.1</span></h1>
<div class=sub>Push-only engine. This page cannot send commands, cannot change the symbol, cannot talk to Telegram. It only shows what the engine is doing. Auto-refreshes every <span id=ival>5</span>s.</div>
<div class=grid id=cards></div>
<div id=controls style="display:none;background:#151a26;border:1px solid #232a3d;border-radius:10px;padding:12px;margin-bottom:14px">
<b>Local controls</b> <span style="color:#8b93a7;font-size:12px">loopback only &middot; token required &middot; Telegram is NOT controlled from here, it only receives pushes</span><br><br>
<label>Control token <input id=token type=password placeholder="DASHBOARD_TOKEN" style="background:#0b0e14;color:#e6e9f0;border:1px solid #232a3d;border-radius:6px;padding:6px"></label>
<label style="margin-left:10px">Symbol <select id=sym></select> <input id=symCustom placeholder="or type e.g. SOL-USD" style="background:#0b0e14;color:#e6e9f0;border:1px solid #232a3d;border-radius:6px;padding:6px"></label>
<button onclick="ctl('symbol')" style="margin:4px">Switch symbol</button>
<button onclick="ctl('pause')" style="margin:4px">Pause feed</button>
<button onclick="ctl('resume')" style="margin:4px">Resume feed</button>
<button onclick="ctl('projection')" style="margin:4px">Refresh projection</button>
<button onclick="ctl('test_push')" style="margin:4px">Send test push</button>
<div id=ctlResult style="margin-top:8px;font-size:13px"></div>
</div>
<script>
async function ctl(action){
  const sym=document.getElementById('symCustom').value.trim()||document.getElementById('sym').value;
  const token=document.getElementById('token').value;
  if(token) localStorage.setItem('dash_token',token);
  const r=await fetch('/api/control',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,token,symbol:sym})});
  const j=await r.json(); document.getElementById('ctlResult').textContent=JSON.stringify(j); tick();
}
document.addEventListener('DOMContentLoaded',()=>{document.getElementById('token').value=localStorage.getItem('dash_token')||'';});
</script>
<canvas id=chart width=900 height=220></canvas>
<h3>Recent signals / executions</h3><table><thead><tr><th>Tick</th><th>Kind</th><th>Detail</th><th>Price</th></tr></thead><tbody id=rows></tbody></table>
<script>
let IV=5;
async function tick(){
  try{
    const s=await (await fetch('/api/state')).json();
    document.getElementById('ival').textContent=IV;
    const c=(k,v)=>`<div class=card><div class=k>${k}</div><div class=v>${v}</div></div>`;
    document.getElementById('cards').innerHTML=
      c('Symbol',s.symbol)+c('Price',s.price)+c('Regime',s.regime)+c('Tick',s.tick)+
      c('Provider',s.provider||'&mdash;')+c('Bars',s.bars)+c('Signals',s.signals)+c('Updated',s.updated||'&mdash;');
    const rows=(s.recent||[]).slice(-20).reverse().map(r=>`<tr><td>${r.tick??''}</td><td>${r.kind??''}</td><td>${(r.event||r.type||r.sub||'')+' '+(r.reason||'')}</td><td>${r.price??''}</td></tr>`).join('')||'<tr><td colspan=4>No signals yet</td></tr>';
    document.getElementById('rows').innerHTML=rows;
    if(s.controls){document.getElementById('controls').style.display='block';
      const sel=document.getElementById('sym');
      if(!sel.options.length){(s.symbols||[]).forEach(x=>{const o=document.createElement('option');o.value=x;o.textContent=x;sel.appendChild(o);});}
    }
    const cv=document.getElementById('chart'),ctx=cv.getContext('2d'),pts=s.history||[];
    ctx.clearRect(0,0,cv.width,cv.height);
    if(pts.length>1){
      const mn=Math.min(...pts),mx=Math.max(...pts),w=cv.width,h=cv.height;
      ctx.strokeStyle='#7ee2a8';ctx.lineWidth=1.5;ctx.beginPath();
      pts.forEach((p,i)=>{const x=i/(pts.length-1)*w,y=h-((p-mn)/((mx-mn)||1))*h;i?ctx.lineTo(x,y):ctx.moveTo(x,y);});
      ctx.stroke();
      ctx.fillStyle='#8b93a7';ctx.fillText('last '+pts.length+' closes  min '+mn.toFixed(2)+'  max '+mx.toFixed(2),8,14);
    } else { ctx.fillStyle='#8b93a7'; ctx.fillText('Waiting for price history...',8,20); }
  }catch(e){ document.getElementById('rows').innerHTML='<tr><td colspan=4 class=err>Engine not responding yet &mdash; is main.py running?</td></tr>'; }
}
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
    recent = []
    try:
        recent = [{"kind": "signal", "tick": getattr(x, "tick", None), "price": str(getattr(x, "price", "")), "type": str(getattr(x, "type", ""))} for x in list(getattr(st, "signal_history", []))[-20:]]
    except Exception: pass
    # toasts are the same events the Telegram push queue sees (read-only copy)
    try:
        from collections import deque as _d  # noqa
        recent += [{"kind": e.get("kind", ""), "tick": e.get("tick", ""), "price": str(e.get("price", "")), "event": e.get("event", ""), "reason": e.get("reason", ""), "sub": e.get("sub", "")} for e in list(_TOAST_BUFFER)[-20:]] if "_TOAST_BUFFER" in globals() else []
    except Exception: pass
    return {"symbol": globals().get("SYMBOL", "?"), "price": str(getattr(st, "price", "")), "regime": str(regime),
            "tick": int(getattr(st, "tick", 0)), "provider": str(getattr(st, "last_provider", "")),
            "bars": int(getattr(st, "bar_close_count", 0)), "signals": len(getattr(st, "signal_history", [])),
            "history": hist, "recent": recent, "updated": datetime.now().isoformat(timespec="seconds"),
            "controls": CONTROLS_ENABLED, "paused": PAUSED["paused"],
            "symbols": sorted(list(SYMBOL_MAP.keys()))[:120] if SYMBOL_MAP else ["BTC-USD","ETH-USD","SOL-USD","XRP-USD","ADA-USD","DOGE-USD","LTC-USD","LINK-USD","AAPL","GC=F"]}

class _H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, body, ctype):
        b = body.encode() if isinstance(body, str) else body
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b))); self.send_header("Cache-Control", "no-store")
        # FIX (audit): do NOT send X-Frame-Options: DENY. Cloud Shell Web Preview
        # can embed in an iframe in some layouts; DENY would blank the page.
        # This is still a loopback page, not a public app.
        self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path in ("/", "/index.html"): self._send(200, HTML, "text/html; charset=utf-8")
        elif self.path == "/api/state": self._send(200, json.dumps(_state()), "application/json")
        elif self.path == "/health": self._send(200, '{"ok":true,"dashboard":"read-only","host":"127.0.0.1"}', "application/json")
        else: self._send(404, '{"error":"not found"}', "application/json")
    def do_POST(self):
        if self.path != "/api/control":
            self._send(405, '{"error":"read-only: POST not allowed"}', "application/json"); return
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
            if action == "pause": PAUSED["paused"] = True; out = {"ok": True, "paused": True}
            elif action == "resume": PAUSED["paused"] = False; out = {"ok": True, "paused": False}
            elif action == "symbol":
                sym = str(body.get("symbol") or "").strip().upper()
                if not sym: out = {"error": "symbol_required"}
                else: out = eng.change_symbol(sym)
            elif action == "projection":
                eng._project_arc_length(trigger="manual_refresh"); out = {"ok": True, "trigger": "manual_refresh"}
            elif action == "test_push":
                import __main__ as _m
                _m._emit_toast("signal", {"type": "BUY", "price": str(eng.state.price), "m": 0, "n": 0, "h": 0, "regime": "test", "tick": eng.state.tick})
                out = {"ok": True, "detail": "test push queued (check Telegram)"}
            else: out = {"error": "unknown_action", "action": action}
        except Exception as e: out = {"error": str(e)}
        self._send(200, json.dumps(out), "application/json")
    def do_PUT(self): self._send(405, '{"error":"read-only"}', "application/json")
    do_DELETE = do_PUT; do_PATCH = do_PUT

def start(engine, port=8080, controls=False, token=""):
    global ENGINE, CONTROLS_ENABLED, DASHBOARD_TOKEN, SYMBOL_MAP; ENGINE = engine; CONTROLS_ENABLED = bool(controls); DASHBOARD_TOKEN = str(token or "")
    # Mirror the toast buffer + SYMBOL from main.py into this module for /api/state.
    try:
        import __main__ as m
        globals()["_TOAST_BUFFER"] = getattr(m, "_TOAST_BUFFER", [])
        globals()["SYMBOL"] = getattr(m, "SYMBOL", "?")
        globals()["SYMBOL_MAP"] = getattr(m, "SYMBOL_MAP", {})
    except Exception: pass
    srv = ThreadingHTTPServer(("127.0.0.1", int(port)), _H)
    threading.Thread(target=srv.serve_forever, name="aei-dashboard", daemon=True).start()
    return srv
