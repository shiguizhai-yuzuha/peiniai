# -*- coding: utf-8 -*-
"""训练看板：localhost:7870

启动
    python tools/dashboard.py

读这些文件（训练脚本会写）
    data/status.json     进度 / loss / 速度 / 计算量
    data/history.jsonl   每一步的 loss
    data/samples.jsonl   每 100 步的样例
    data/pairs.jsonl     训练集（画角色分布）
"""

import io
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from string import Template

import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
matplotlib.rcParams["axes.unicode_minus"] = False
import matplotlib.pyplot as plt
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
STATUS = os.path.join(DATA, "status.json")
HISTORY = os.path.join(DATA, "history.jsonl")
SAMPLES = os.path.join(DATA, "samples.jsonl")
PAIRS = os.path.join(DATA, "pairs.jsonl")
PORT = 7870


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def read_jsonl(path, limit=None):
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    except Exception:
        pass
    return rows[-limit:] if limit else rows


DARK = "#171a21"

def png_loss():
    hist = read_jsonl(HISTORY)
    fig, ax = plt.subplots(figsize=(9, 3.2), dpi=120, facecolor=DARK)
    ax.set_facecolor(DARK)
    for sp in ax.spines.values():
        sp.set_color("#3a4150")
    ax.tick_params(colors="#8b93a1")
    if hist:
        df = pd.DataFrame(hist)
        ax.plot(df["step"], df["loss"], lw=1, alpha=.45, color="#8899aa")
        ax.plot(df["step"], df["loss"].rolling(15, min_periods=1).mean(),
                lw=2, color="#e06c5a", label="15-step smooth")
        lg = ax.legend(loc="upper right", fontsize=8)
        for t in lg.get_texts():
            t.set_color("#9fb4c7")
        ax.set_xlabel("step", color="#8b93a1")
        ax.set_ylabel("loss", color="#8b93a1")
    else:
        ax.text(.5, .5, "no loss yet", ha="center", va="center",
                transform=ax.transAxes, color="#6e7683")
    ax.grid(alpha=.2)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=DARK)
    plt.close(fig)
    return buf.getvalue()


def png_persona():
    rows = read_jsonl(PAIRS)
    fig, ax = plt.subplots(figsize=(9, 2.8), dpi=120)
    if rows:
        df = pd.DataFrame(rows)
        cnt = df["persona"].value_counts().head(12)
        cnt.sort_values().plot(kind="barh", ax=ax, color="#4a6fa5")
        ax.set_xlabel("samples")
    else:
        ax.text(.5, .5, "no data", ha="center", va="center",
                transform=ax.transAxes, color="#888")
    ax.grid(alpha=.2, axis="x")
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()


def human(n):
    n = float(n or 0)
    for unit in ["", "K", "M", "G", "T", "P", "E"]:
        if abs(n) < 1000:
            return "%.2f%s" % (n, unit)
        n /= 1000.0
    return "%.2fZ" % n


PAGE = Template("""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>Train Dashboard</title>
<style>
 body{margin:0;background:#0f1115;color:#e8e8ea;font:14px/1.6 "Segoe UI","Microsoft YaHei",sans-serif}
 .wrap{max-width:1100px;margin:0 auto;padding:20px}
 h1{font-size:18px;font-weight:600;margin:0 0 14px}
 .cards{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:16px}
 .card{background:#171a21;border:1px solid #232733;border-radius:10px;padding:12px 14px}
 .k{color:#8b93a1;font-size:12px}
 .v{font-size:20px;font-weight:600;margin-top:4px}
 .bar{font-family:Consolas,monospace;color:#7ac08c;letter-spacing:1px;font-size:12px}
 .sec{background:#171a21;border:1px solid #232733;border-radius:10px;padding:14px;margin-bottom:16px}
 .s{padding:6px 0;border-bottom:1px dashed #232733}
 .st{color:#d6a94a;font-family:Consolas,monospace;margin-right:8px}
 .muted{color:#6e7683}
 .imgbox{background:#171a21;border-radius:8px;overflow:hidden}
 .imgbox img{width:100%;display:block}
</style></head><body><div class="wrap">
<h1>魈公引擎 · 训练看板</h1>
<div class="cards">
  <div class="card"><div class="k">步数</div><div class="v" id="vStep">$step / $total</div>
    <div class="bar" id="vBar">[$bar] $pct%</div></div>
  <div class="card"><div class="k">loss</div><div class="v" id="vLoss">$loss</div>
    <div class="k" id="vUpd">更新 $updated</div></div>
  <div class="card"><div class="k">速度 / 剩余</div><div class="v" id="vSps">$sps 步/秒</div>
    <div class="k" id="vEta">$eta</div></div>
  <div class="card"><div class="k">计算量（已算 / 总量）</div><div class="v" id="vFd">$fd</div>
    <div class="k" id="vFt">$ft FLOPs · 剩 $fpct%</div></div>
</div>
<div class="sec">
  <div class="k">token 进度</div>
  <div class="v" style="font-size:16px" id="vTok">$td / $tt token</div>
  <div class="k">参数 $params · batch $batch · seq $seq · 训练集 $npairs 条</div>
</div>
<div class="sec"><div class="k" style="margin-bottom:8px">loss 曲线</div>
  <div class="imgbox"><img id="imgLoss" src="/loss.png?t=$ts" alt="loss"></div></div>
<div class="sec"><div class="k" style="margin-bottom:6px">最近的生成样例</div>$samples</div>
</div>
<script>
function human(n){
  n = Number(n||0);
  const u = ["", "K", "M", "G", "T", "P", "E"];
  let i = 0;
  while (Math.abs(n) >= 1000 && i < u.length-1){ n /= 1000; i++; }
  return n.toFixed(2) + u[i];
}
let lastImgStep = -1;
async function tick(){
  try{
    const r = await fetch("/status.json", {cache:"no-store"});
    const s = await r.json();
    const step = s.step||0, total = Math.max(1, s.total||1);
    const pct = 100*step/total;
    const fill = Math.floor(pct/100*40);
    document.getElementById("vStep").textContent = step + " / " + total;
    document.getElementById("vBar").textContent = "[" + "#".repeat(fill) + "-".repeat(40-fill) + "] " + pct.toFixed(1) + "%";
    document.getElementById("vLoss").textContent = (s.loss||0).toFixed(3);
    document.getElementById("vUpd").textContent = "更新 " + (s.updated||"-");
    document.getElementById("vSps").textContent = (s.step_per_sec||0).toFixed(2) + " 步/秒";
    const eta = s.eta_sec||0;
    document.getElementById("vEta").textContent = eta > 3600
      ? Math.floor(eta/3600) + "h" + String(Math.floor((eta%3600)/60)).padStart(2,"0") + "m"
      : Math.floor(eta/60) + "m" + String(eta%60).padStart(2,"0") + "s";
    document.getElementById("vFd").textContent = human(s.flops_done);
    document.getElementById("vFt").textContent = human(s.flops_total) + " FLOPs · 剩 " + (100-pct).toFixed(0) + "%";
    document.getElementById("vTok").textContent = human(s.tokens_done) + " / " + human(s.tokens_total) + " token";
    // 曲线：先在内存里load好，再换上去，避免闪一下白
    if (step - lastImgStep >= 5 || lastImgStep < 0){
      lastImgStep = step;
      const box = document.getElementById("imgLoss");
      const pre = new Image();
      pre.onload = () => { box.src = pre.src; };
      pre.src = "/loss.png?t=" + Date.now();
    }
  }catch(e){}
}
tick();
setInterval(tick, 3000);
</script>
</body></html>""")


def page():
    s = read_json(STATUS, {}) or {}
    step = s.get("step", 0)
    total = max(1, s.get("total", 1))
    pct = 100.0 * step / total
    eta = s.get("eta_sec", 0) or 0
    eta_txt = ("%dh%02dm" % (eta // 3600, (eta % 3600) // 60)) if eta > 3600 \
        else ("%dm%02ds" % (eta // 60, eta % 60))
    samples = read_jsonl(SAMPLES, 12)
    n_pairs = len(read_jsonl(PAIRS))

    sample_html = "".join(
        "<div class='s'><span class='st'>step %s</span> %s</div>"
        % (x.get("step"), (x.get("text") or "").replace("<", "&lt;"))
        for x in reversed(samples)
    ) or "<div class='s muted'>还没有样例</div>"

    # 文本火花线
    hist = read_jsonl(HISTORY, 80)
    spark = "no loss yet"
    if hist:
        vals = [h.get("loss", 0) for h in hist]
        lo, hi = min(vals), max(vals)
        rng = (hi - lo) or 1
        blocks = " .:-=+*#%@"
        spark = "".join(blocks[min(9, int((v - lo) / rng * 9))] for v in vals)
        spark += "\n%.2f .. %.2f（最近 80 步）" % (lo, hi)

    # 角色分布文本
    rows = read_jsonl(PAIRS)
    plines = []
    if rows:
        cnt = {}
        for r in rows:
            cnt[r["persona"]] = cnt.get(r["persona"], 0) + 1
        top = sorted(cnt.items(), key=lambda kv: -kv[1])[:8]
        mx = top[0][1] if top else 1
        for name, n in top:
            plines.append("%-10s %5d  %s" % (name, n, "#" * int(n / mx * 30)))
    persona_lines = "\n".join(plines) or "no data"

    fill = int(pct / 100 * 40)
    html = PAGE.substitute(
        step=step, total=total, pct="%.1f" % pct,
        bar="#" * fill + "-" * (40 - fill),
        loss="%.3f" % (s.get("loss", 0) or 0),
        updated=s.get("updated", "-"),
        sps="%.2f" % (s.get("step_per_sec", 0) or 0),
        eta=eta_txt,
        fd=human(s.get("flops_done", 0)), ft=human(s.get("flops_total", 0)),
        fpct="%.0f" % (100.0 * (1 - step / total)),
        td=human(s.get("tokens_done", 0)), tt=human(s.get("tokens_total", 0)),
        params=human(s.get("params", 0)), batch=s.get("batch", "-"),
        seq=s.get("seq", "-"), npairs=n_pairs,
        samples=sample_html, ts=int(time.time()),
        spark=spark, persona_lines=persona_lines,
    )
    return html.encode("utf-8")


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            if self.path.startswith("/loss.png"):
                body, ctype = png_loss(), "image/png"
            elif self.path.startswith("/persona.png"):
                body, ctype = png_persona(), "image/png"
            elif self.path.startswith("/history.json"):
                n = 80
                if "n=" in self.path:
                    try:
                        n = int(self.path.split("n=")[1].split("&")[0])
                    except Exception:
                        n = 80
                body, ctype = json.dumps(read_jsonl(HISTORY, n)).encode(), "application/json"
            elif self.path.startswith("/status.json"):
                body, ctype = json.dumps(read_json(STATUS, {})).encode(), "application/json"
            else:
                body, ctype = page(), "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception as e:
            self.send_error(500, str(e))

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print("看板： http://127.0.0.1:%d" % PORT)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
