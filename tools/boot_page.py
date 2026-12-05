# -*- coding: utf-8 -*-
"""陪你的启动页：声明 → 预热 → 测速 → 推荐 → 进主界面。

全程离线：只连本机 Ollama（127.0.0.1:11434），不出网。

    python tools/boot_page.py
    浏览器 http://127.0.0.1:7859/
"""

import json
import os
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from string import Template

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_decl_candidates = [
    os.path.join(ROOT, "开发日志", "声明_魈公引擎_20261202.md"),
    os.path.join(ROOT, "声明.md"),
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "声明.md"),
]
DECLARATION = next((p for p in _decl_candidates if os.path.exists(p)), _decl_candidates[0])
AGREE_FLAG = os.path.join(ROOT, "data", "boot_agreed.flag")
OLLAMA = "http://127.0.0.1:11434"
PORT = int(os.getenv("BOOT_PORT", "7859"))
MAIN_PORT = int(os.getenv("MAIN_PORT", "7860"))

STATE = {"models": [], "bench": {}, "busy": False, "step": "等待开始"}


def ollama_tags():
    try:
        with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=5) as r:
            return json.loads(r.read().decode()).get("models") or []
    except Exception:
        return []


def list_models():
    out = []
    for m in ollama_tags():
        name = m.get("name") or ""
        if not name.startswith("xiaogong:"):
            continue
        size_gb = (m.get("size") or 0) / 1024 ** 3
        out.append({"name": name, "size_gb": round(size_gb, 1)})
    out.sort(key=lambda x: x["size_gb"])
    return out


def _gen(name, prompt, num_predict):
    body = json.dumps({
        "model": name, "prompt": prompt, "stream": False,
        "options": {"num_predict": num_predict, "num_ctx": 2048, "temperature": 0.8},
    }).encode()
    req = urllib.request.Request(OLLAMA + "/api/generate", data=body,
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=900) as r:
        d = json.loads(r.read().decode())
    return time.time() - t0, (d.get("eval_count") or 0), (d.get("response") or "")


def bench_one(name, prompt="今天好累", num_predict=32):
    """先跑一次把模型装进内存（这算加载时间），再跑一次只看纯生成速度。"""
    t_load, _, _ = _gen(name, "你好", 1)          # 冷启动：加载权重
    time.sleep(0.2)
    dt, n, text = _gen(name, prompt, num_predict)  # 热启动：真实速度
    return {
        "load": round(t_load, 1),
        "sec": round(dt, 1),
        "tokens": n,
        "tps": round(n / max(dt, 1e-6), 1) if n else 0,
        "text": text.replace("\n", " ")[:80],
    }


def recommend():
    """先看 7B-q4（质量最好），它跑得动就推它；跑不动退而求其次。"""
    b = STATE["bench"]
    if not b:
        return None

    def info(name):
        r = b.get(name) or {}
        size = next((m["size_gb"] for m in STATE["models"] if m["name"] == name), 0)
        return r, size

    for name in ("xiaogong:7b-q4", "xiaogong:7b"):
        r, size = info(name)
        if r.get("tps", 0) >= 2.0:
            return {"name": name, "tps": r["tps"], "size_gb": size,
                    "why": "质量最好，速度也够（%.1f tok/s）" % r["tps"]}

    scored = []
    for name, r in b.items():
        if r.get("tps"):
            _, size = info(name)
            scored.append((r["tps"] - size * 0.3, name, r, size))
    if not scored:
        return None
    scored.sort(reverse=True)
    _, name, r, size = scored[0]
    return {"name": name, "tps": r["tps"], "size_gb": size,
            "why": "在你这台机器上跑得最快"}


def md_to_html(md):
    """极简 markdown → html，够声明用。"""
    html, in_code = [], False
    for line in md.splitlines():
        s = line.rstrip()
        if s.startswith("```"):
            html.append("</pre>" if in_code else "<pre>")
            in_code = not in_code
            continue
        if in_code:
            html.append(s.replace("<", "&lt;"))
            continue
        if s.startswith("# "):
            html.append("<h1>%s</h1>" % s[2:])
        elif s.startswith("## "):
            html.append("<h2>%s</h2>" % s[3:])
        elif s.startswith("### "):
            html.append("<h3>%s</h3>" % s[4:])
        elif s.startswith("**") and s.endswith("**") and len(s) > 4:
            html.append("<p><b>%s</b></p>" % s[2:-2])
        elif s.strip() == "---":
            html.append("<hr>")
        elif s.strip():
            html.append("<p>%s</p>" % s.replace("**", ""))
    if in_code:
        html.append("</pre>")
    return "\n".join(html)


PAGE = """<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>陪你</title><style>
 :root{--bg:#0b0e13;--card:#12161d;--line:#232833;--txt:#dfe6ee;--dim:#6e7683;--acc:#e06c5a;--ok:#7ac08c}
 *{box-sizing:border-box}
 body{margin:0;min-height:100vh;background:radial-gradient(1200px 600px at 50% -10%,#17202c 0%,#0b0e13 60%);
   color:var(--txt);font:15px/1.75 "Segoe UI","Microsoft YaHei",sans-serif;display:flex;
   align-items:center;justify-content:center;padding:24px}
 .wrap{width:min(860px,100%)}
 .brand{font-size:13px;letter-spacing:6px;color:var(--dim);text-align:center;margin-bottom:10px}
 h1{font-size:26px;margin:0 0 4px;text-align:center;font-weight:600}
 .sub{color:var(--dim);text-align:center;font-size:13px;margin-bottom:22px}
 .card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin-bottom:14px}
 .decl{max-height:38vh;overflow:auto;font-size:13.5px;color:#b9c6d4;line-height:1.8;
   padding-right:8px;border-bottom:1px dashed var(--line);margin-bottom:12px}
 .decl h1{font-size:18px;text-align:left;margin:6px 0}
 .decl h2{font-size:15px;margin:14px 0 6px;color:#e8eef4}
 .decl pre{background:#0d1015;border:1px solid #1d222b;border-radius:8px;padding:10px;
   font:12.5px/1.6 Consolas,monospace;color:#9fb4c7;overflow:auto}
 .decl hr{border:none;border-top:1px solid var(--line);margin:14px 0}
 .row{display:flex;gap:10px;align-items:center;justify-content:space-between;flex-wrap:wrap}
 label.agree{display:flex;gap:8px;align-items:center;color:#c3cedb;font-size:14px;cursor:pointer}
 button{border:1px solid var(--line);background:#1a212c;color:var(--txt);padding:9px 18px;
   border-radius:9px;font-size:14px;cursor:pointer;transition:.2s}
 button:hover:not(:disabled){border-color:var(--acc);color:#fff}
 button.primary{background:linear-gradient(180deg,#e06c5a,#c2563f);border-color:#e06c5a;color:#fff;font-weight:600}
 button:disabled{opacity:.4;cursor:not-allowed}
 .bar{height:8px;background:#1c2230;border-radius:4px;overflow:hidden;margin-top:10px}
 .bar>i{display:block;height:100%;width:0;background:linear-gradient(90deg,#e06c5a,#f0a08c);
   transition:width .4s ease}
 .m{display:flex;justify-content:space-between;align-items:center;padding:9px 0;border-bottom:1px solid #1b212b}
 .m:last-child{border:none}
 .m .n{font-family:Consolas,monospace;font-size:13.5px}
 .m .r{font-size:13px;color:var(--dim)}
 .ok{color:var(--ok)}
 .rec{background:linear-gradient(180deg,#16211a,#121814);border-color:#2c4a35}
 .badge{display:inline-block;background:#7ac08c22;color:#9fd6b0;border:1px solid #2c4a35;
   border-radius:6px;padding:1px 8px;font-size:12px;margin-left:8px}
 pre.log{background:#0d1015;border:1px solid #1d222b;border-radius:8px;padding:10px;
   font:12px/1.6 Consolas,monospace;color:#9fb4c7;max-height:120px;overflow:auto}
 .ghost{color:var(--dim);font-size:12.5px;text-align:center;margin-top:10px}
</style></head><body><div class="wrap">
  <div class="brand">PEINI</div>
  <h1>陪你</h1>
  <div class="sub">本地版 · 不联网 · 数据只在你这台电脑</div>
  <div style="max-width:720px;margin:0 auto 16px;padding:10px 14px;border:1px solid #3a2a22;
       background:#1c1512;border-radius:10px;color:#e8b9a8;font-size:13px;line-height:1.7">
    <b>启动前须知</b><br>
    一、这是本地版，和网页端<b>记忆不互通</b>，两边各记各的。<br>
    二、本地版不联网，模型跑在你自己电脑上，速度取决于你这台机器。<br>
    三、本地版会编造名字和细节，它学的是语气，不是事实。
  </div>

  <div class="card">
    <div class="decl">%%DECL%%</div>
    <div class="row">
      <label class="agree"><input type="checkbox" id="agree" onchange="document.getElementById('go').disabled=!this.checked">
        我已阅读并同意上述声明</label>
      <button id="go" class="primary" disabled onclick="start()">开始</button>
    </div>
  </div>

  <div class="card" id="benchcard" style="display:none">
    <div class="row"><b>正在预热与测速</b><span id="step" class="r">—</span></div>
    <div class="bar"><i id="prog"></i></div>
    <div id="models" style="margin-top:12px"></div>
    <div id="rec" style="margin-top:12px"></div>
    <div class="row" style="margin-top:14px">
      <span class="ghost" style="text-align:left">全程只连本机 Ollama，不访问外网</span>
      <button id="enter" class="primary" onclick="enter()" disabled>进入陪你</button>
    </div>
    <pre class="log" id="log" style="margin-top:12px;display:none"></pre>
  </div>
</div>

<script>
const MODELS = %%MODELS%%;
let done = 0;

function start(){
  document.getElementById("benchcard").style.display = "block";
  document.getElementById("step").textContent = "加载模型…";
  document.getElementById("agree").disabled = true;
  document.getElementById("go").disabled = true;
  const enterBtn = document.getElementById("enter");
  enterBtn.disabled = false;          // 随时能进，不用等测速
  fetch("/api/warmup", {method:"POST"}).catch(()=>{});
  poll();
}

async function poll(){
  try{
    const s = await (await fetch("/api/state", {cache:"no-store"})).json();
    document.getElementById("step").textContent = s.step;
    const n = Object.keys(s.bench || {}).length;
    document.getElementById("prog").style.width = Math.min(100, n / Math.max(1, s.models.length) * 100) + "%";
    document.getElementById("models").innerHTML = (s.models || []).map(m => {
      const r = (s.bench || {})[m.name];
      const right = r ? `<span class="ok">${r.tps} tok/s · ${r.sec}s</span>` : `<span class="r">待测</span>`;
      return `<div class="m"><span class="n">${m.name} <span class="r">${m.size_gb} GB</span></span>${right}</div>`;
    }).join("");
    if (s.recommend){
      document.getElementById("rec").innerHTML =
        `<div class="card rec" style="margin:0"><b>推荐：${s.recommend.name}</b>` +
        `<span class="badge">${s.recommend.tps} tok/s</span>` +
        `<div class="r" style="margin-top:6px">${s.recommend.why || "速度与体积的平衡点"}</div></div>`;
      // 按钮已常显，这里只更新推荐卡片
    }
    if (s.step !== "完成") setTimeout(poll, 1200);
  }catch(e){ setTimeout(poll, 1500); }
}

async function enter(){
  const btn = document.getElementById("enter");
  btn.disabled = true;
  const tip = document.getElementById("step");
  tip.textContent = "正在启动主界面…";
  await fetch("/api/enter", {method:"POST"}).catch(()=>{});
  const url = "http://127.0.0.1:%%MAINPORT%%/";
  for (let i = 0; i < 90; i++){
    await new Promise(r => setTimeout(r, 1000));
    try{
      await fetch(url, {mode:"no-cors", cache:"no-store"});
      location.href = url;
      return;
    }catch(e){
      tip.textContent = "正在启动主界面…（" + (i+1) + " 秒）";
    }
  }
  tip.textContent = "启动超时了，看看黑窗口里报了什么";
  btn.disabled = false;
}
</script></body></html>"""


def page():
    try:
        md = open(DECLARATION, encoding="utf-8").read()
    except Exception:
        md = "# 声明\n\n（找不到声明文件）"
    html = (PAGE
            .replace("%%DECL%%", md_to_html(md))
            .replace("%%MODELS%%", json.dumps(STATE["models"], ensure_ascii=False))
            .replace("%%MAINPORT%%", str(MAIN_PORT)))
    return html.encode("utf-8")


def state_json():
    s = dict(STATE)
    s["recommend"] = recommend()
    return json.dumps(s, ensure_ascii=False).encode("utf-8")


def do_warmup():
    STATE["busy"] = True
    STATE["models"] = list_models()
    STATE["step"] = "预热 1.5B…"
    # 先小后大，先出结果
    for m in STATE["models"]:
        STATE["step"] = "预热 %s…" % m["name"]
        try:
            r = bench_one(m["name"])
            STATE["bench"][m["name"]] = r
        except Exception as e:
            STATE["bench"][m["name"]] = {"tps": 0, "sec": 0, "tokens": 0,
                                         "text": "失败：" + str(e)[:40]}
    STATE["step"] = "完成"
    STATE["busy"] = False


class H(BaseHTTPRequestHandler):
    def _send(self, body, ctype="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/state"):
            self._send(state_json())
        else:
            self._send(page(), "text/html; charset=utf-8")

    def do_POST(self):
        if self.path.startswith("/api/warmup"):
            if not STATE["busy"]:
                import threading
                threading.Thread(target=do_warmup, daemon=True).start()
            self._send(json.dumps({"ok": True}).encode())
        elif self.path.startswith("/api/enter"):
            os.makedirs(os.path.dirname(AGREE_FLAG), exist_ok=True)
            rec = recommend() or {}
            with open(AGREE_FLAG, "w", encoding="utf-8") as f:
                json.dump({"agreed": time.strftime("%Y-%m-%d %H:%M:%S"),
                           "model": rec.get("name", "")}, f, ensure_ascii=False)
            self._send(json.dumps({"ok": True, "model": rec.get("name", "")}).encode())
        else:
            self._send(json.dumps({"ok": False}).encode())

    def log_message(self, *a):
        pass


def make_server(port=None):
    STATE["models"] = list_models()
    return ThreadingHTTPServer(("127.0.0.1", port or PORT), H)


if __name__ == "__main__":
    print("启动页： http://127.0.0.1:%d" % PORT)
    make_server().serve_forever()
