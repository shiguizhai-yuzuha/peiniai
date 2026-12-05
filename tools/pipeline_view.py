# -*- coding: utf-8 -*-
"""训练流程可视化（直播用）：localhost:7871

把训练的六个环节摊开：
  ①  数据：条数、长度分布、角色分布
  ②  分词：输入一句话，看它被切成什么 token
  ③  组批：随机抽一条样本，看喂进去的样子
  ④  前向 / 损失：实时 loss 曲线
  ⑤  反向 / 更新：可训练参数、学习率、步数
  ⑥  存档 / 评估：最近的生成样例

启动
    python tools/pipeline_view.py
"""

import io
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from string import Template
from urllib.parse import parse_qs, urlparse

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
PAIRS = os.path.join(DATA, "pairs.jsonl")
STATUS = os.path.join(DATA, "status.json")
HISTORY = os.path.join(DATA, "history.jsonl")
SAMPLES = os.path.join(DATA, "samples.jsonl")
PORT = 7871

_tok = None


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


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def get_tok():
    global _tok
    if _tok is None:
        from transformers import AutoTokenizer
        _tok = AutoTokenizer.from_pretrained(
            r"D:\本地部署ai\modelscope\models\Qwen--Qwen2.5-1.5B-Instruct\snapshots\master",
            trust_remote_code=True)
    return _tok


def loss_svg(width=760, height=200):
    """把 loss 画成 SVG（不依赖 matplotlib，直播时缩放不糊）。"""
    hist = read_jsonl(HISTORY, 400)
    if len(hist) < 2:
        return "<div class='muted'>还没有 loss 数据</div>"
    xs = [h["step"] for h in hist]
    ys = [h["loss"] for h in hist]
    x0, x1 = min(xs), max(xs) or 1
    y0, y1 = min(ys), max(ys)
    if y1 - y0 < 1e-6:
        y1 = y0 + 1
    pad = 24
    def px(x):
        return pad + (x - x0) / max(1, x1 - x0) * (width - 2 * pad)
    def py(y):
        return height - pad - (y - y0) / (y1 - y0) * (height - 2 * pad)
    raw = " ".join("%.1f,%.1f" % (px(x), py(y)) for x, y in zip(xs, ys))
    # 15 点滑动平均
    smooth = []
    for i in range(len(ys)):
        seg = ys[max(0, i - 14):i + 1]
        smooth.append(sum(seg) / len(seg))
    sm = " ".join("%.1f,%.1f" % (px(x), py(y)) for x, y in zip(xs, smooth))
    return ("<svg viewBox='0 0 %d %d' width='100%%' height='%d'>"
            "<polyline points='%s' fill='none' stroke='#4a5568' stroke-width='1'/>"
            "<polyline points='%s' fill='none' stroke='#e06c5a' stroke-width='2'/>"
            "<text x='%d' y='16' fill='#8b93a1' font-size='12'>loss %.2f – %.2f</text>"
            "</svg>") % (width, height, height, raw, sm, pad, y0, y1)



ANIM_HTML = Template("""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>训练动画</title>
<style>
 body{margin:0;background:#0b0e13;color:#e8e8ea;font:15px/1.7 "Segoe UI","Microsoft YaHei",sans-serif;overflow:hidden}
 .stage{position:relative;width:1180px;height:860px;margin:0 auto}
 .pipe{position:absolute;left:60px;top:150px;width:1060px;height:6px;background:#1d222b;border-radius:3px}
 .dot{position:absolute;left:0;top:-7px;width:20px;height:20px;border-radius:50%;background:#e06c5a;
      box-shadow:0 0 18px #e06c5a88;animation:run 12s linear infinite}
 @keyframes run{0%{left:0;opacity:1}100%{left:1040px;opacity:1}}
 .node{position:absolute;top:96px;width:150px;text-align:center}
 .node .box{width:120px;height:66px;margin:0 auto;border:1px solid #2a3140;border-radius:12px;
      background:#12161d;display:flex;align-items:center;justify-content:center;font-size:13px;
      transition:all .4s ease;color:#9fb4c7}
 .node .box.on{border-color:#e06c5a;box-shadow:0 0 26px #e06c5a55;color:#fff;transform:translateY(-6px)}
 .node .cap{margin-top:10px;font-size:12px;color:#6e7683}
 .tok{position:absolute;top:210px;padding:3px 8px;background:#1b2230;border-radius:5px;
      font-family:Consolas,monospace;font-size:12px;color:#a8c0d8;opacity:0;animation:flow 12s linear infinite}
 @keyframes flow{0%{opacity:0;transform:translateY(40px)}12%{opacity:1;transform:translateY(0)}
                 55%{opacity:1}70%{opacity:0;transform:translateY(-30px)}100%{opacity:0}}
 .panel{position:absolute;left:60px;top:330px;width:1060px;height:250px;background:#11151b;
      border:1px solid #1d222b;border-radius:14px;padding:18px 22px}
 .big{font-size:44px;font-weight:700;letter-spacing:-1px}
 .lbl{color:#8b93a1;font-size:12px;letter-spacing:2px}
 .bar{height:8px;background:#232833;border-radius:4px;overflow:hidden;margin-top:8px}
 .bar>i{display:block;height:100%;background:linear-gradient(90deg,#7ac08c,#4a9e6a)}
 .grid{display:flex;gap:26px}
 .cell{flex:1}
 .desc{position:absolute;left:60px;top:38px;width:1060px}
 h1{font-size:18px;margin:0;color:#e8e8ea}
 .now{color:#e06c5a;font-weight:600}
</style></head><body>
<div class="stage">
  <div class="desc"><h1>模型是怎么训出来的 · <span class="now" id="now">数据</span></h1></div>
  <div class="pipe"><div class="dot"></div></div>

  <div class="node" style="left:20px"><div class="box" id="n0">① 数据</div><div class="cap">14220 对</div></div>
  <div class="node" style="left:170px"><div class="box" id="n1">② 分词</div><div class="cap">→ token</div></div>
  <div class="node" style="left:320px"><div class="box" id="n2">③ 组批</div><div class="cap">batch</div></div>
  <div class="node" style="left:470px"><div class="box" id="n3">④ 前向</div><div class="cap">logits</div></div>
  <div class="node" style="left:620px"><div class="box" id="n4">⑤ 损失</div><div class="cap">cross-entropy</div></div>
  <div class="node" style="left:770px"><div class="box" id="n5">⑥ 反向</div><div class="cap">梯度</div></div>
  <div class="node" style="left:920px"><div class="box" id="n6">⑦ 更新</div><div class="cap">AdamW</div></div>
  <div class="node" id="n7wrap" style="left:1070px;top:96px;width:60px"><div class="box" id="n7" style="width:56px">⑧</div></div>

  <div class="tok" style="left:170px;animation-delay:.2s">今天</div>
  <div class="tok" style="left:230px;animation-delay:.5s">好</div>
  <div class="tok" style="left:290px;animation-delay:.8s">累</div>
  <div class="tok" style="left:350px;animation-delay:1.1s">，</div>
  <div class="tok" style="left:410px;animation-delay:1.4s">想</div>

  <div class="panel">
    <div class="grid">
      <div class="cell"><div class="lbl">STEP</div><div class="big" id="pStep">0</div>
        <div class="bar"><i id="pBar" style="width:0%"></i></div></div>
      <div class="cell"><div class="lbl">LOSS</div><div class="big" id="pLoss">4.41</div></div>
      <div class="cell"><div class="lbl">可训练参数</div><div class="big" style="font-size:30px">1.08M</div>
        <div class="lbl" style="margin-top:6px">占 15.5 亿的 0.07%</div></div>
      <div class="cell"><div class="lbl">已计算（浮点运算）</div>
        <div class="big" id="pFlops" style="font-size:26px">0</div>
        <div class="lbl" style="margin-top:6px" id="pFlopsLeft">剩余 —</div></div>
      <div class="cell" style="flex:0 0 200px"><div class="lbl">② 总进度：每满 100 步亮一格（100 格 = 训练完）</div>
        <div id="grid" style="display:grid;grid-template-columns:repeat(10,10px);gap:3px;margin-top:8px"></div>
        <div class="lbl" style="margin-top:8px">① 当前每步：一格一次，满 100 清空</div>
        <div id="grid2" style="display:grid;grid-template-columns:repeat(10,10px);gap:3px;margin-top:6px"></div>
      </div>
    </div>
  </div>
</div>
<div style="position:absolute;left:60px;top:600px;width:1060px;display:flex;gap:20px">
  <div style="flex:1 1 46%;background:#11151b;border:1px solid #1d222b;border-radius:12px;padding:10px 14px">
    <div class="lbl">LOSS 曲线</div>$loss_svg</div>
  <div style="flex:1 1 46%;background:#11151b;border:1px solid #1d222b;border-radius:12px;padding:10px 14px">
    <div class="lbl">最近的生成</div><div id="samples" style="font-family:Consolas,monospace;font-size:12px;color:#9fb4c7;margin-top:6px">$samples</div></div>
</div>
<script>
const NAMES = ["数据","分词","组批","前向","损失","反向","更新","存档"];
const DESC = [
 "14220 对问答，就是 14220 个「他说 → 她说」",
 "文字切成 token：今天 / 好 / 累，模型只认这个",
 "每步从这里开始：随机取一条，拼成 256 token",
 "1.5B 参数跑一遍，输出每个位置对全词表的分数",
 "正确答案的概率越低，loss 越大",
 "从 loss 往回求梯度，只求 LoRA 那 108 万个参数",
 "AdamW 更新，步数 +1",
 "每 500 步存一次，断电也能接"
];
const SAVE_EVERY = 500;
let lastStep = -1, total = 10000, curLoss = 0;
let timer = null;

function build(id, n){
  const g = document.getElementById(id);
  if (!g) return null;
  if (g.childElementCount === 0) for (let i=0;i<n;i++) g.appendChild(document.createElement("i"));
  return g;
}
function paint(id, n, color){
  const g = build(id, 100);
  if (!g) return;
  for (let i=0;i<g.childElementCount;i++)
    g.children[i].style.background = i < n ? color : "#232833";
}

function light(i){
  document.querySelectorAll(".box").forEach(b => b.classList.remove("on"));
  const el = document.getElementById("n" + i);
  if (el) el.classList.add("on");
  document.getElementById("now").textContent = NAMES[i];
  document.getElementById("pDesc").textContent = DESC[i];
}

const CELLS = 100;          // 大格子：100 格 × 100 步 = 10000 步
function makeGrid(id, n){
  const g = document.getElementById(id);
  if (!g || g.childElementCount) return g;
  for (let i = 0; i < n; i++){
    const d = document.createElement("i");
    d.style.cssText = "display:block;width:10px;height:10px;border-radius:2px;background:#232833";
    g.appendChild(d);
  }
  return g;
}
function paint(step){
  const macro = makeGrid("grid", CELLS);
  const filled = Math.min(CELLS, Math.floor(step / (10000 / CELLS)));
  for (let i = 0; i < macro.childElementCount; i++)
    macro.children[i].style.background = i < filled ? "#7ac08c" : "#232833";

  const micro = makeGrid("grid2", 100);
  const n = step % 100;                       // 每 100 步清零重来
  for (let i = 0; i < micro.childElementCount; i++)
    micro.children[i].style.background = i < n ? "#e06c5a" : "#232833";
}
function setNumbers(step, loss, flops, flopsTotal){
  document.getElementById("pStep").textContent = String(step).padStart(4,"0") + " / " + total;
  document.getElementById("pBar").style.width = Math.min(100, step / Math.max(1,total) * 100).toFixed(1) + "%";
  document.getElementById("pLoss").textContent = Number(loss).toFixed(2);
  if (typeof flops === "number") {
    document.getElementById("pFlops").textContent = flops.toLocaleString("en-US");
    if (typeof flopsTotal === "number" && flopsTotal > 0) {
      document.getElementById("pFlopsLeft").textContent = "剩余 " + Math.max(0, flopsTotal - flops).toLocaleString("en-US");
    }
  }
  paint(step);
}

// 收到一个新步数，就按真实节拍把 ③→⑦ 走一遍
function playStep(saveFlash){
  const seq = [2, 3, 4, 5, 6];          // 组批 / 前向 / 损失 / 反向 / 更新
  let k = 0;
  if (timer) clearInterval(timer);
  light(seq[0]);
  timer = setInterval(() => {
    k++;
    if (k < seq.length) { light(seq[k]); }
    else {
      clearInterval(timer); timer = null;
      if (saveFlash) { light(7); }        // 到 500 的倍数，亮一下“存档”
    }
  }, 700);
}

async function sync(){
  try{
    const r = await fetch("/status.json", {cache:"no-store"});
    const s = await r.json();
    if (typeof s.step !== "number") return;
    total = s.total || total;
    curLoss = s.loss || curLoss;
    setNumbers(s.step, curLoss, s.flops_done, s.flops_total);
    if (s.step !== lastStep){
      const flash = (s.step % SAVE_EVERY === 0) && s.step > 0;
      lastStep = s.step;
      playStep(flash);
    }
  }catch(e){}
}
sync();
setInterval(sync, 900);
setInterval(() => location.reload(), 30000);
</script>
</body></html>""")


PAGE = Template("""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>训练流程</title>
<style>
 body{margin:0;background:#0d1015;color:#e8e8ea;font:15px/1.7 "Segoe UI","Microsoft YaHei",sans-serif}
 .wrap{max-width:1080px;margin:0 auto;padding:26px}
 h1{font-size:20px;margin:0 0 6px}
 .sub{color:#8b93a1;font-size:13px;margin-bottom:20px}
 .step{background:#161a21;border:1px solid #232833;border-radius:12px;padding:16px 18px;margin-bottom:14px}
 .n{display:inline-block;width:24px;height:24px;line-height:24px;text-align:center;border-radius:50%;
    background:#e06c5a;color:#111;font-weight:700;font-size:13px;margin-right:8px}
 .t{font-weight:600;font-size:16px}
 .row{display:flex;gap:18px;flex-wrap:wrap;margin-top:10px}
 .cell{flex:1 1 200px;background:#11151b;border:1px solid #1d222b;border-radius:8px;padding:10px 12px}
 .k{color:#8b93a1;font-size:12px}
 .v{font-size:22px;font-weight:600}
 .bar{height:6px;background:#232833;border-radius:3px;overflow:hidden;margin-top:6px}
 .bar>i{display:block;height:100%;background:#7ac08c}
 .mono{font-family:Consolas,monospace;font-size:12px;color:#9fb4c7;word-break:break-all}
 .muted{color:#6e7683}
 input[type=text]{width:100%;padding:8px 10px;background:#0b0e13;border:1px solid #232833;color:#e8e8ea;border-radius:6px}
 .tok{display:inline-block;margin:3px 4px 0 0;padding:2px 6px;background:#1b2230;border-radius:4px;
      font-family:Consolas,monospace;font-size:12px;color:#a8c0d8}
</style></head><body><div class="wrap">
<h1>模型是怎么训出来的</h1>
<div class="sub">数据 → 分词 → 组批 → 前向/损失 → 反向/更新 → 存档/评估（每 5 秒刷新）</div>

<div class="step"><span class="n">1</span><span class="t">数据</span>
  <div class="row">
    <div class="cell"><div class="k">问答对</div><div class="v">$pairs</div></div>
    <div class="cell"><div class="k">她的台词总字数</div><div class="v">$chars</div></div>
    <div class="cell"><div class="k">平均长度</div><div class="v">$avg 字</div></div>
    <div class="cell"><div class="k">角色数</div><div class="v">$personas</div></div>
  </div>
</div>

<div class="step"><span class="n">2</span><span class="t">分词</span>
  <div class="sub" style="margin:6px 0 8px">输入一句话，看它被切成几块（模型只认 token，不认字）</div>
  <input type="text" id="q" value="今天好累，想早点睡" oninput="doTok()">
  <div style="margin-top:8px" id="tokout"><span class="muted">输入后自动切分</span></div>
</div>

<div class="step"><span class="n">3</span><span class="t">组批</span>
  <div class="sub" style="margin:6px 0 8px">随机抽一条样本，这就是喂进模型的样子</div>
  <div class="mono">用户：$sample_user</div>
  <div class="mono" style="margin-top:4px">她：$sample_asst</div>
</div>

<div class="step"><span class="n">4</span><span class="t">前向 / 损失</span>
  <div class="row">
    <div class="cell"><div class="k">当前 loss</div><div class="v">$loss</div></div>
    <div class="cell"><div class="k">步数</div><div class="v">$step / $total</div>
      <div class="bar"><i style="width:$pct%"></i></div></div>
    <div class="cell"><div class="k">速度</div><div class="v">$sps 步/秒</div></div>
    <div class="cell"><div class="k">剩余</div><div class="v">$eta</div></div>
  </div>
  <div style="margin-top:10px">$loss_svg</div>
</div>

<div class="step"><span class="n">5</span><span class="t">反向 / 更新</span>
  <div class="row">
    <div class="cell"><div class="k">总参数</div><div class="v">$params</div></div>
    <div class="cell"><div class="k">可训练参数</div><div class="v">$trainable</div></div>
    <div class="cell"><div class="k">占比</div><div class="v">$ratio%</div></div>
    <div class="cell"><div class="k">已算</div><div class="v">$flops</div></div>
  </div>
</div>

<div class="step"><span class="n">6</span><span class="t">存档 / 评估</span>
  <div class="sub" style="margin:6px 0 8px">每 200 步生成一段，肉眼判断“像不像”</div>
  $samples
</div>

</div>
<script>
let timer;
function doTok(){
  clearTimeout(timer);
  timer = setTimeout(async () => {
    const t = document.getElementById("q").value || "";
    try{
      const r = await fetch("/tokenize?q=" + encodeURIComponent(t));
      const d = await r.json();
      const box = document.getElementById("tokout");
      box.innerHTML = "<span class='muted'>" + d.count + " 个 token：</span><br>" +
        d.tokens.map(x => "<span class='tok'>" + x.replace(/</g,"&lt;") + "</span>").join("");
    }catch(e){}
  }, 250);
}
doTok();
setInterval(() => location.reload(), 5000);
</script>
</body></html>""")


def human(n):
    n = float(n or 0)
    for u in ["", "K", "M", "G", "T", "P"]:
        if abs(n) < 1000:
            return "%.2f%s" % (n, u)
        n /= 1000.0
    return "%.2fE" % n


def anim_page():
    smp = read_jsonl(SAMPLES, 3)
    sample_html = "<br>".join(
        "<b style='color:#d6a94a'>step %s</b> %s" % (x.get("step"), (x.get("text") or "").replace("<", "&lt;"))
        for x in reversed(smp)
    ) or "<span class='muted'>还没有样例</span>"
    return ANIM_HTML.substitute(loss_svg=loss_svg(560, 150), samples=sample_html).encode("utf-8")


def page():
    rows = read_jsonl(PAIRS)
    s = read_json(STATUS, {}) or {}
    step, total = s.get("step", 0), max(1, s.get("total", 1))
    eta = s.get("eta_sec", 0) or 0
    eta_txt = "%dh%02dm" % (eta // 3600, (eta % 3600) // 60) if eta > 3600 else "%dm%02ds" % (eta // 60, eta % 60)
    chars = sum(len(r["assistant"]) for r in rows) if rows else 0
    personas = len({r["persona"] for r in rows}) if rows else 0
    sample = rows[-1] if rows else {"user": "-", "assistant": "-"}

    smp = read_jsonl(SAMPLES, 6)
    sample_html = "".join(
        "<div class='mono'><b style='color:#d6a94a'>step %s</b> %s</div>"
        % (x.get("step"), (x.get("text") or "").replace("<", "&lt;"))
        for x in reversed(smp)
    ) or "<div class='muted'>还没有样例</div>"

    return PAGE.substitute(
        pairs=len(rows), chars="%.1f 万" % (chars / 10000) if chars else "0",
        avg="%.0f" % (chars / max(1, len(rows))),
        personas=personas,
        sample_user=(sample["user"] or "")[:160].replace("<", "&lt;"),
        sample_asst=(sample["assistant"] or "")[:200].replace("<", "&lt;"),
        loss="%.3f" % (s.get("loss", 0) or 0),
        step=step, total=total, pct="%.1f" % (100 * step / total),
        sps="%.2f" % (s.get("step_per_sec", 0) or 0), eta=eta_txt,
        loss_svg=loss_svg(),
        params=human(s.get("params", 0)), trainable="1.08M",
        ratio="0.07",
        flops=human(s.get("flops_done", 0)) + " FLOPs",
        samples=sample_html,
    ).encode("utf-8")


def tokenize(q):
    try:
        tok = get_tok()
        ids = tok.encode(q)
        toks = [tok.decode([i]) for i in ids]
        return {"count": len(ids), "tokens": toks[:80], "ids": ids[:40]}
    except Exception as e:
        return {"count": 0, "tokens": ["ERR:" + str(e)[:60]], "ids": []}




TERM_HTML = Template("""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>终端</title><style>
 body{margin:0;background:#0b0e13;color:#c8d3dd;font:14px/1.5 Consolas,"Microsoft YaHei",monospace}
 pre{margin:0;padding:22px}
</style></head><body><pre id="t">$body</pre>
<script>setInterval(async()=>{try{const r=await fetch("/term.txt",{cache:"no-store"});
 document.getElementById("t").textContent=await r.text();}catch(e){}},2000);</script>
</body></html>""")


def term_text():
    s = read_json(STATUS, {}) or {}
    step, total = s.get("step", 0), max(1, s.get("total", 1))
    pct = 100.0 * step / total
    per = max(1, total // 100)
    mf = min(100, step // per)
    macro = ["".join("##" if r * 10 + c < mf else ".." for c in range(10)) for r in range(10)]
    n = step % 100
    micro = ["".join("██" if r * 10 + c < n else "░░" for c in range(10)) for r in range(10)]
    fd = s.get("flops_done", 0) or 0
    ft = s.get("flops_total", 0) or 0
    eta = s.get("eta_sec", 0) or 0
    L = []
    L.append("  陪你 · 训练进度   %s" % time.strftime("%H:%M:%S"))
    L.append("  " + "-" * 66)
    L.append("  step  %5d / %d   %5.1f%%    loss %.3f    %.3f 步/秒    剩 %dh%02dm" % (
        step, total, pct, s.get("loss", 0), s.get("step_per_sec", 0), eta // 3600, (eta % 3600) // 60))
    L.append("  已算  %s FLOPs" % format(int(fd), ","))
    L.append("  剩余  %s FLOPs" % format(int(max(0, ft - fd)), ","))
    L.append("")
    L.append("  ② 总进度（每满 %d 步亮一格，100 格 = 训练完）    ① 当前 100 步（每步一格）" % per)
    for r in range(10):
        L.append("  %s            %s" % (macro[r], micro[r]))
    L.append("")
    L.append("  " + "#" * int(pct / 100 * 46) + "-" * (46 - int(pct / 100 * 46)) + "  %5.1f%%" % pct)
    return "\n".join(L)



LIVE_HTML = Template("""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<title>陪你 · 训练直播</title><style>
 *{box-sizing:border-box}
 html,body{margin:0;height:100%;overflow:hidden;background:#0b0e13;color:#dfe6ee;
   font:14px/1.55 "Segoe UI","Microsoft YaHei",sans-serif}
 .app{height:100vh;padding:16px 20px;display:flex;flex-direction:column;gap:14px}
 h1{font-size:15px;margin:0;color:#8b93a1;letter-spacing:2px;font-weight:500}
 .pipewrap{position:relative;height:74px;flex:0 0 auto}
 .pipe{position:absolute;left:2%;right:2%;top:44px;height:4px;background:#1d222b;border-radius:2px}
 .dot{position:absolute;top:-6px;width:16px;height:16px;border-radius:50%;background:#e06c5a;
   box-shadow:0 0 16px #e06c5a88;transition:left .6s ease}
 .nodes{position:absolute;left:0;right:0;top:8px;display:flex;justify-content:space-between}
 .node{width:12%;text-align:center;padding:6px 2px;border:1px solid #232833;border-radius:9px;
   font-size:12px;color:#8b93a1;background:#0f1319;transition:all .35s}
 .node.on{border-color:#e06c5a;color:#fff;background:#171b22;box-shadow:0 0 18px #e06c5a44}
 .mid{display:flex;gap:26px;align-items:flex-start;flex:0 0 auto}
 .cap{font-size:11px;color:#6e7683;margin-bottom:6px;letter-spacing:1px}
 .cellg{display:grid;grid-template-columns:repeat(20,14px);gap:4px}
 .cellg i{display:block;width:14px;height:14px;border-radius:3px;background:#232833}
 .stats{display:flex;gap:26px;flex:1;flex-wrap:wrap}
 .k{font-size:11px;color:#6e7683;letter-spacing:1px}
 .big{font-size:26px;font-weight:700}
 .bottom{flex:1 1 auto;min-height:0;display:flex;gap:22px}
 .chart{flex:1 1 auto;min-width:0;display:flex;flex-direction:column;min-height:0}
 .chart svg{flex:1;width:100%;min-height:0}
 .side{flex:0 0 400px;min-height:0;overflow:hidden;font-family:Consolas,monospace;
   font-size:12.5px;line-height:1.7;color:#9fb4c7}
 #samples{margin-top:6px}
</style></head><body><div class="app">
  <h1>模型是怎么训出来的</h1>

  <div class="pipewrap">
    <div class="pipe"><div class="dot" id="dot" style="left:0"></div></div>
    <div class="nodes">
      <div class="node" id="n0">① 数据</div>
      <div class="node" id="n1">② 分词</div>
      <div class="node" id="n2">③ 组批</div>
      <div class="node" id="n3">④ 前向</div>
      <div class="node" id="n4">⑤ 损失</div>
      <div class="node" id="n5">⑥ 反向</div>
      <div class="node" id="n6">⑦ 更新</div>
      <div class="node" id="n7">⑧ 存档</div>
    </div>
  </div>

  <div class="mid">
    <div>
      <div class="cap">② 总进度 · 每满 100 步亮一格（100 格 = 训练完）</div>
      <div class="cellg" id="macro">$macro</div>
    </div>
    <div>
      <div class="cap">① 当前 100 步 · 一格一步，满 100 清空</div>
      <div class="cellg" id="micro">$micro</div>
    </div>
    <div class="stats">
      <div><div class="k">STEP</div><div class="big" id="vStep">$step</div></div>
      <div><div class="k">LOSS</div><div class="big" id="vLoss">$loss</div></div>
      <div><div class="k">速度</div><div class="big" id="vSps">$sps</div></div>
      <div><div class="k">剩余</div><div class="big" id="vEta">$eta</div></div>
      <div style="flex:1 1 100%"><div class="k">已计算 FLOPs</div>
        <div id="vFlops" style="font-size:15px;color:#a9bccd">$flops</div>
        <div class="k" style="margin-top:4px">剩余</div>
        <div id="vFlopsLeft" style="font-size:15px;color:#8b93a1">$flops_left</div></div>
    </div>
  </div>

  <div class="bottom">
    <div class="chart"><div class="k">LOSS 曲线</div>
      <svg id="chart" viewBox="0 0 1200 300" preserveAspectRatio="none"></svg></div>
    <div class="side"><div class="k">最近的生成（每 200 步一条）</div>
      <div id="samples"></div></div>
  </div>
</div>
<script>
// 真实耗时占比：组批 3%、前向 33%、损失 2%、反向 60%、更新 2%
const STAGES = [2,3,4,5,6];
const WEIGHT = [0.03, 0.33, 0.02, 0.60, 0.02];
let stage = 0, stageAt = 0, lastStep = -1, stepMs = 5000;

function build(id){
  const g = document.getElementById(id);
  if (!g) return null;
  if (g.childElementCount === 0) for (let i=0;i<100;i++) g.appendChild(document.createElement("i"));
  return g;
}
function paint(id, n, color){
  const g = build(id);
  if (!g) return;
  for (let i=0;i<g.childElementCount;i++)
    g.children[i].style.background = i < n ? color : "#232833";
}
function light(i){
  for (let k=0;k<8;k++){ const el = document.getElementById("n"+k); if (el) el.classList.remove("on"); }
  const el = document.getElementById("n"+i);
  if (el) el.classList.add("on");
  const dot = document.getElementById("dot");
  if (dot) dot.style.left = (i / 7 * 100) + "%";
}
function ticker(){
  const now = Date.now();
  if (!stageAt) stageAt = now;
  const dur = stepMs * WEIGHT[stage];
  if (now - stageAt > dur){
    stageAt = now;
    if (stage < STAGES.length - 1){ stage++; light(STAGES[stage]); }
  }
}
setInterval(ticker, 200);

async function sync(){
  try{
    const s = await (await fetch("/status.json",{cache:"no-store"})).json();
    if (typeof s.step !== "number") return;
    const step = s.step, total = s.total || 1;
    paint("macro", Math.min(100, Math.floor(step / (total/100))), "#7ac08c");
    paint("micro", step % 100, "#e06c5a");
    document.getElementById("vStep").textContent = step + " / " + total;
    document.getElementById("vLoss").textContent = (s.loss||0).toFixed(3);
    document.getElementById("vSps").textContent = (s.step_per_sec||0).toFixed(2);
    const eta = s.eta_sec||0;
    document.getElementById("vEta").textContent = Math.floor(eta/3600)+"h"+String(Math.floor(eta%3600/60)).padStart(2,"0")+"m";
    const sps = s.step_per_sec || 0;
    if (sps > 0) stepMs = Math.min(60000, Math.max(300, 1000 / sps));
    const fd = s.flops_done || 0, ft = s.flops_total || 0;
    document.getElementById("vFlops").textContent = Math.round(fd).toLocaleString("en-US");
    document.getElementById("vFlopsLeft").textContent = Math.round(Math.max(0, ft - fd)).toLocaleString("en-US");
    if (step !== lastStep){
      lastStep = step; stage = 0; stageAt = Date.now(); light(2);
    }
  }catch(e){}
}
async function samples(){
  try{
    const a = await (await fetch("/samples.json?n=4",{cache:"no-store"})).json();
    if (!a || !a.length) return;
    document.getElementById("samples").innerHTML = a.map(x =>
      "<div><b style='color:#d6a94a'>step " + x.step + "</b> " +
      ((x.q ? "<span style='color:#6e7683'>" + x.q + " → </span>" : "") +
       String(x.text||"").replace(/</g,"&lt;")) + "</div>").join("");
  }catch(e){}
}
async function chart(){
  try{
    const h = await (await fetch("/history.json?n=400",{cache:"no-store"})).json();
    if (!h || h.length < 2) return;
    const xs = h.map(p=>p.step), ys = h.map(p=>p.loss);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const sx = v => 40 + (v-x0)/Math.max(1,x1-x0)*1120;
    const sy = v => 230 - (v-y0)/Math.max(0.01,y1-y0)*190;
    const raw = xs.map((x,i)=> sx(x)+","+sy(ys[i])).join(" ");
    const sm = [];
    for (let i=0;i<ys.length;i++){
      const a = Math.max(0, i-14);
      const seg = ys.slice(a, i+1);
      sm.push(seg.reduce((p,q)=>p+q,0)/seg.length);
    }
    const pts = xs.map((x,i)=> sx(x)+","+sy(sm[i])).join(" ");
    document.getElementById("chart").innerHTML =
      "<polyline points='"+raw+"' fill='none' stroke='#e06c5a33' stroke-width='1'/>" +
      "<polyline points='"+pts+"' fill='none' stroke='#e06c5a' stroke-width='2.5'/>" +
      "<text x='40' y='20' fill='#6e7683' font-size='13'>loss "+y0.toFixed(2)+" – "+y1.toFixed(2)+"</text>" +
      "<text x='1080' y='250' fill='#6e7683' font-size='13'>step "+x1+"</text>";
  }catch(e){}
}
sync(); chart(); samples();
setInterval(sync, 1000);
setInterval(chart, 8000);
setInterval(samples, 5000);
</script>
</body></html>""")


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlparse(self.path)
        try:
            if u.path == "/tokenize":
                q = (parse_qs(u.query).get("q") or [""])[0]
                body, ctype = json.dumps(tokenize(q), ensure_ascii=False).encode(), "application/json"
            elif u.path == "/live":
                st = read_json(STATUS, {}) or {}
                step0, tot0 = st.get("step", 0), max(1, st.get("total", 1))
                mf0 = min(100, step0 // max(1, tot0 // 100))
                nf0 = step0 % 100
                cells = lambda n, col: "".join(
                    "<i style='background:%s'></i>" % (col if k < n else "#232833") for k in range(100))
                eta0 = st.get("eta_sec", 0) or 0
                body = LIVE_HTML.substitute(
                    macro=cells(mf0, "#7ac08c"), micro=cells(nf0, "#e06c5a"),
                    step=step0, total=tot0,
                    loss="%.3f" % (st.get("loss", 0) or 0),
                    sps="%.2f" % (st.get("step_per_sec", 0) or 0),
                    eta="%dh%02dm" % (eta0 // 3600, (eta0 % 3600) // 60),
                    flops=format(int(st.get("flops_done", 0) or 0), ","),
                    flops_left=format(int(max(0, (st.get("flops_total", 0) or 0) - (st.get("flops_done", 0) or 0))), ",")).encode("utf-8")
                ctype = "text/html; charset=utf-8"
            elif u.path == "/samples.json":
                body, ctype = json.dumps(read_jsonl(SAMPLES, int((parse_qs(u.query).get("n") or ["4"])[0]))).encode(), "application/json"
            elif u.path == "/history.json":
                body, ctype = json.dumps(read_jsonl(HISTORY, int((parse_qs(u.query).get("n") or ["300"])[0]))).encode(), "application/json"
            elif u.path == "/term":
                body, ctype = TERM_HTML.substitute(body=term_text()).encode("utf-8"), "text/html; charset=utf-8"
            elif u.path == "/term.txt":
                body, ctype = term_text().encode("utf-8"), "text/plain; charset=utf-8"
            elif u.path == "/anim":
                self.send_response(302)
                self.send_header("Location", "/live")
                self.end_headers()
                return
            elif u.path == "/status.json":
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
    print("训练流程页： http://127.0.0.1:%d" % PORT)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
