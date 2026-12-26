"""Local dark-mode web studio served by the standard library."""

from __future__ import annotations

import base64
import io
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image

from papergrade import __version__
from papergrade.demo import generate_demo_document, generate_demo_memo
from papergrade.engine import STOCKS, GradeOptions, grade, list_stocks

MAX_UPLOAD = 25 * 1024 * 1024
PREVIEW_MAX = 1000

_cache: dict[str, Image.Image] = {}
_lock = threading.Lock()


def demo_source(kind: str) -> Image.Image:
    with _lock:
        if kind not in _cache:
            _cache[kind] = generate_demo_memo(900, 1200) if kind == "memo" else generate_demo_document(900, 1200)
        return _cache[kind]


def _decode_upload(data_url: str) -> Image.Image:
    payload = data_url.split(",", 1)[-1]
    raw = base64.b64decode(payload)
    if len(raw) > MAX_UPLOAD:
        raise ValueError("uploaded image is too large (25 MB limit)")
    im = Image.open(io.BytesIO(raw))
    im.load()
    return im


def render_request(req: dict) -> bytes:
    stock = req.get("stock", "broadsheet-1920")
    if stock not in STOCKS:
        raise ValueError(f"unknown stock: {stock}")
    src = _decode_upload(req["image"]) if req.get("image") else demo_source(req.get("demo", "gazette"))
    if not req.get("full") and max(src.size) > PREVIEW_MAX:
        src = src.copy()
        src.thumbnail((PREVIEW_MAX, PREVIEW_MAX), Image.Resampling.LANCZOS)

    def num(key):
        v = req.get(key)
        return None if v is None else float(v)

    pos = req.get("stamp_pos") or [0.66, 0.885]
    opts = GradeOptions(
        grain=num("grain"),
        foxing=num("foxing"),
        bleed=num("bleed"),
        halftone=num("halftone"),
        vignette=num("vignette"),
        crease=req.get("crease") or None,
        crease_strength=num("crease_strength"),
        stamp=req.get("stamp"),
        stamp_color=req.get("stamp_color") or None,
        stamp_angle=float(req.get("stamp_angle", -14.0)),
        stamp_pos=(float(pos[0]), float(pos[1])),
        stamp_scale=float(req.get("stamp_scale", 0.8)),
        intensity=float(req.get("intensity", 1.0)),
        seed=int(req.get("seed", 1926)),
        redactions=tuple(tuple(b) for b in req["redactions"]) if "redactions" in req else None,
    )
    out = grade(src, stock, opts)
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue()


def stocks_payload() -> list[dict]:
    return [
        {
            "slug": s.slug,
            "name": s.name,
            "era": s.era,
            "description": s.description,
            "grain": s.grain,
            "foxing": s.foxing,
            "bleed": s.bleed,
            "halftone": s.halftone,
            "vignette": s.vignette,
            "crease": s.crease,
            "crease_strength": s.crease_strength,
            "stamp": s.stamp or "",
        }
        for s in (STOCKS[k] for k in list_stocks())
    ]


class Handler(BaseHTTPRequestHandler):
    server_version = "papergrade/" + __version__

    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, INDEX_HTML.encode("utf-8"), "text/html; charset=utf-8")
        elif self.path == "/api/stocks":
            self._send(200, json.dumps(stocks_payload()).encode(), "application/json")
        else:
            self._send(404, b"not found", "text/plain")

    def do_POST(self):
        if self.path != "/api/render":
            self._send(404, b"not found", "text/plain")
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n > MAX_UPLOAD * 2:
                raise ValueError("request too large")
            req = json.loads(self.rfile.read(n) or b"{}")
            png = render_request(req)
        except Exception as exc:  # report to the UI and keep serving
            self._send(400, json.dumps({"error": str(exc)}).encode(), "application/json")
            return
        name = f"papergrade-{req.get('stock', 'broadsheet-1920')}.png"
        self._send(200, png, "image/png", {"Content-Disposition": f'attachment; filename="{name}"'})


def make_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), Handler)


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> None:
    httpd = make_server(host, port)
    url = f"http://{host}:{httpd.server_address[1]}/"
    print(f"papergrade studio  ->  {url}   (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


INDEX_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>papergrade studio</title>
<style>
:root { color-scheme: dark; }
:root{--bg:#14110e;--panel2:#241f1a;--line:#342c24;--ivory:#ece4d2;--muted:#a89a82;--gold:#c4a060}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(1200px 600px at 60% -10%,#2a231c 0%,var(--bg) 60%);color:var(--ivory);
 font:14px/1.45 "Liberation Sans",system-ui,sans-serif;min-height:100vh}
header{display:flex;align-items:baseline;gap:18px;padding:20px 28px;border-bottom:1px solid var(--line)}
header h1{margin:0;font:700 26px/1 "Liberation Serif",Georgia,serif;letter-spacing:.32em}
header span{color:var(--muted);letter-spacing:.2em;font-size:11px;text-transform:uppercase}
main{display:grid;grid-template-columns:340px 1fr;min-height:calc(100vh - 70px)}
aside{border-right:1px solid var(--line);padding:20px 22px;background:rgba(0,0,0,.18);overflow:auto}
section.stage{display:flex;flex-direction:column;align-items:center;padding:26px;gap:16px}
h2{font-size:11px;letter-spacing:.22em;text-transform:uppercase;color:var(--gold);margin:18px 0 10px;font-weight:600}
h2:first-child{margin-top:0}
.stocks{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.stock{background:var(--panel2);border:1px solid var(--line);border-radius:6px;padding:9px 10px;cursor:pointer;transition:.15s}
.stock:hover{border-color:#5a4a36}
.stock.on{border-color:var(--gold);box-shadow:0 0 0 1px var(--gold) inset;background:#2c251d}
.stock b{display:block;font:700 13px "Liberation Serif",Georgia,serif}
.stock small{color:var(--muted);font-size:10.5px;letter-spacing:.08em;text-transform:uppercase}
.desc{color:var(--muted);font-size:12px;margin:10px 2px 0;min-height:34px}
label.row{display:grid;grid-template-columns:112px 1fr 40px;align-items:center;gap:8px;margin:7px 0}
label.row output{color:var(--muted);text-align:right;font-variant-numeric:tabular-nums;font-size:12px}
input[type=range]{width:100%;accent-color:var(--gold)}
select,input[type=text],input[type=number]{width:100%;background:var(--panel2);color:var(--ivory);border:1px solid var(--line);
 border-radius:5px;padding:7px 9px;font:inherit}
input[type=color]{width:100%;height:32px;background:var(--panel2);border:1px solid var(--line);border-radius:5px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.field{margin:7px 0}.field label{display:block;color:var(--muted);font-size:11.5px;margin-bottom:4px}
.btns{display:flex;gap:8px;flex-wrap:wrap}
button,.file{background:var(--panel2);color:var(--ivory);border:1px solid var(--line);border-radius:5px;padding:8px 12px;
 cursor:pointer;font:inherit}
button:hover,.file:hover{border-color:var(--gold)}
button.primary{background:linear-gradient(#d4b070,#b8904e);color:#1a140c;border-color:#d4b070;font-weight:700;letter-spacing:.04em}
.file input{display:none}
.preview{box-shadow:0 30px 60px rgba(0,0,0,.6),0 0 0 1px #3a3128;background:#000}
.preview img{display:block;max-height:calc(100vh - 190px);max-width:100%}
.bar{display:flex;gap:14px;align-items:center;color:var(--muted);font-size:12px}
.bar b{color:var(--ivory)}
#status.err{color:#e08a7a}

@media (max-width: 900px) {
  header, .bar { flex-wrap: wrap; gap: 8px; }
  header, aside, section.stage { padding: 14px; }
  main { grid-template-columns: minmax(0, 1fr); }
  aside { overflow: visible; }
  .stocks > *, .two > *, label.row > * { min-width: 0; }
  .preview img { height: auto; }
  .bar, .desc { overflow-wrap: anywhere; }
}
@media (max-width: 420px) {
  label.row { grid-template-columns: 98px minmax(0, 1fr) 38px; }
  .two { grid-template-columns: 1fr; }
}
</style>
</head>
<body>
<header><h1>PAPERGRADE</h1><span>studio &middot; archival print &amp; paper compositor</span></header>
<main>
<aside>
 <h2>Archival stock</h2>
 <div class="stocks" id="stocks"></div>
 <div class="desc" id="desc"></div>

 <h2>Source</h2>
 <div class="btns">
  <button data-demo="gazette">Gazette demo</button>
  <button data-demo="memo">Memo demo</button>
  <label class="file">Upload&hellip;<input type="file" id="upload" accept="image/*"></label>
 </div>

 <h2>Artifacts</h2>
 <div id="sliders"></div>
 <div class="field"><label for="crease">Fold creases</label>
  <select id="crease"><option value="">stock default</option><option value="none">none</option>
   <option value="bi-fold">bi-fold</option><option value="tri-fold">tri-fold</option><option value="crumpled">crumpled</option></select></div>

 <h2>Rubber stamp</h2>
 <div class="field"><input type="text" id="stamp" aria-label="Rubber stamp text" placeholder="blank = no stamp"></div>
 <div class="btns" style="margin-bottom:8px">
  <button data-stamp="DECLASSIFIED">DECLASSIFIED</button><button data-stamp="ARCHIVE">ARCHIVE</button>
  <button data-stamp="">No stamp</button></div>
 <div class="two">
  <div class="field"><label for="stamp_color">Ink colour</label><input type="color" id="stamp_color" value="#5a4a8a"></div>
  <div class="field"><label for="stamp_angle">Angle &deg;</label><input type="number" id="stamp_angle" value="-14" step="1"></div>
 </div>
 <div id="stampSliders"></div>
 <div class="field"><label for="seed">Seed</label><input type="number" id="seed" value="1926"></div>
</aside>
<section class="stage">
 <div class="bar"><span>Preview: <b id="cur">&mdash;</b></span><span id="status"></span>
  <button class="primary" id="download">Download PNG</button></div>
 <div class="preview"><img id="out" alt="preview"></div>
</section>
</main>
<script>
const SLIDERS=[
 ["intensity","Intensity",0,1,0.01],
 ["grain","Fibre grain",0,0.25,0.005],
 ["foxing","Foxing spots",0,1.5,0.01],
 ["bleed","Ink bleed",0,1,0.01],
 ["halftone","Halftone",0,1,0.01],
 ["vignette","Vignette",0,1.2,0.01],
 ["crease_strength","Crease depth",0,1.2,0.01]];
const SSTAMP=[["stamp_scale","Stamp size",0.3,1.6,0.01,0.8],["stamp_x","Stamp X",0,1,0.01,0.66],["stamp_y","Stamp Y",0,1,0.01,0.885]];
let stocks=[], cur=null, image=null, demo="gazette", timer=null, overrides={}, stampTouched=false;
const $=id=>document.getElementById(id);

function mkSlider(box,key,label,min,max,step,val){
 const l=document.createElement("label"); l.className="row";
 l.innerHTML=`<span>${label}</span><input type="range" id="s_${key}" min="${min}" max="${max}" step="${step}" value="${val}"><output id="o_${key}"></output>`;
 box.appendChild(l);
 const inp=l.querySelector("input");
 const upd=()=>$("o_"+key).textContent=(+inp.value).toFixed(2);
 inp.addEventListener("input",()=>{upd(); if(!key.startsWith("stamp_")) overrides[key]=true; schedule();});
 upd();
}
function selectStock(slug){
 cur=stocks.find(s=>s.slug===slug); overrides={}; stampTouched=false;
 document.querySelectorAll(".stock").forEach(e=>e.classList.toggle("on",e.dataset.slug===slug));
 $("desc").textContent=cur.description;
 for(const [k] of SLIDERS){ const v = k==="intensity"?1:cur[k]; $("s_"+k).value=v; $("o_"+k).textContent=(+v).toFixed(2);}
 $("stamp").value=cur.stamp||"";
 $("cur").textContent=cur.name;
 schedule();
}
function payload(full){
 const p={stock:cur.slug, demo, full:!!full, crease:$("crease").value,
  stamp_angle:+$("stamp_angle").value, stamp_scale:+$("s_stamp_scale").value,
  stamp_pos:[+$("s_stamp_x").value,+$("s_stamp_y").value], seed:+$("seed").value||1926,
  intensity:+$("s_intensity").value};
 if(stampTouched) p.stamp=$("stamp").value===""?"none":$("stamp").value;
 for(const k of ["grain","foxing","bleed","halftone","vignette","crease_strength"]) if(overrides[k]) p[k]=+$("s_"+k).value;
 if(image) p.image=image;
 if(window.__stampColorTouched) p.stamp_color=$("stamp_color").value;
 return p;
}
let seq=0, lastUrl=null;
async function render(){
 if(!cur) return;
 const my=++seq; $("status").textContent="rendering\u2026"; $("status").className="";
 try{
  const r=await fetch("/api/render",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload(false))});
  if(!r.ok){const e=await r.json(); throw new Error(e.error||r.status);}
  const b=await r.blob(); if(my!==seq) return;
  if(lastUrl) URL.revokeObjectURL(lastUrl);
  lastUrl=URL.createObjectURL(b); $("out").src=lastUrl; $("status").textContent="";
 }catch(e){ $("status").textContent=e.message; $("status").className="err"; }
}
function schedule(){ clearTimeout(timer); timer=setTimeout(render,180); }
async function init(){
 stocks=await (await fetch("/api/stocks")).json();
 const box=$("stocks");
 for(const s of stocks){ const d=document.createElement("div"); d.className="stock"; d.dataset.slug=s.slug;
  d.innerHTML=`<b>${s.name}</b><small>${s.era}</small>`; d.onclick=()=>selectStock(s.slug); box.appendChild(d);}
 for(const s of SLIDERS) mkSlider($("sliders"),...s, s[0]==="intensity"?1:0);
 for(const s of SSTAMP) mkSlider($("stampSliders"),...s);
 document.querySelectorAll("[data-demo]").forEach(b=>b.onclick=()=>{demo=b.dataset.demo; image=null; schedule();});
 document.querySelectorAll("[data-stamp]").forEach(b=>b.onclick=()=>{$("stamp").value=b.dataset.stamp; stampTouched=true; schedule();});
 $("upload").onchange=e=>{const f=e.target.files[0]; if(!f) return; const rd=new FileReader();
  rd.onload=()=>{image=rd.result; schedule();}; rd.readAsDataURL(f);};
 $("stamp").addEventListener("input",()=>{stampTouched=true; schedule();});
 for(const id of ["crease","stamp_angle","seed"]) $(id).addEventListener("input",schedule);
 $("stamp_color").addEventListener("input",()=>{window.__stampColorTouched=true; schedule();});
 $("download").onclick=async()=>{
  const r=await fetch("/api/render",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload(true))});
  if(!r.ok) return; const a=document.createElement("a"); a.href=URL.createObjectURL(await r.blob());
  a.download=`papergrade-${cur.slug}.png`; a.click();};
 selectStock(stocks[0].slug);
}
init();
</script>
</body>
</html>
"""
