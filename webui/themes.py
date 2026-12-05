# -*- coding: utf-8 -*-
"""主题商店 —— 界面风格按主题售卖（试用一天，之后按标价永久）。

对外
    GET  /store                      商店页
    GET  /api/themes?u=              主题列表 + 我的状态
    POST /api/theme/trial            {u, slug}  开始一天试用
    POST /api/theme/buy              {u, slug}  按标价永久解锁
    GET  /app/theme/<slug>?u=        带鉴权的主题页

规则
    · 每个用户、每个主题，试用只有一次，24 小时
    · 试用到期后不能再用，只能购买
    · 购买扣 2.00 元，已购买的不再扣
    · default 永久免费，不走商店
"""

import os
import sqlite3
import time

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_APP_DIR = os.path.join(_ROOT, "static", "app")
_THEME_DIR = os.path.join(_ROOT, "static", "themes")
_DB = os.environ.get("PEINI_DB") or os.path.join(_ROOT, "love_bot.db")

PRICE = 2.0
TRIAL_SECONDS = 24 * 3600

# slug → (显示名, 文件名, 简介)
THEMES = [
    ("default", "默认", "index.html", "白纸黑字，最省事的一套", 0.0),
    ("tide", "潮汐", "index.tide.html", "鲸鱼、海面和宋体，米黄纸色（免费）", 0.0),
    ("radio", "深夜电台", "index.radio.html", "收音机、调谐与忙音，像在深夜电台里说话", 3.0),
    ("post", "海边邮局", "index.post.html", "把聊天写成一封封信，角色就是收件人", 5.0),
    ("lasttrain", "末班车窗", "index.lasttrain.html", "黑白雨夜里，只有那张背景图是彩色的", 5.0),
]
_THEME_MAP = {t[0]: t for t in THEMES}


def _conn():
    c = sqlite3.connect(_DB, timeout=10)
    c.execute("""create table if not exists theme_own(
        user_id text not null, slug text not null,
        state text not null,            -- trial / owned
        trial_at integer default 0,
        bought_at integer default 0,
        primary key(user_id, slug))""")
    c.commit()
    return c


def _row(c, uid, slug):
    r = c.execute("select state, trial_at, bought_at from theme_own where user_id=? and slug=?",
                  (uid, slug)).fetchone()
    return {"state": r[0], "trial_at": r[1], "bought_at": r[2]} if r else None


def status_of(uid, slug):
    """返回 (状态, 剩余秒数)。状态：free / none / trial / expired / owned"""
    t = _THEME_MAP.get(slug)
    if not t:
        return "unknown", 0
    if t[4] <= 0:
        return "free", 0
    if not uid:
        return "none", 0
    c = _conn()
    try:
        r = _row(c, uid, slug)
    finally:
        c.close()
    if not r:
        return "none", 0
    if r["state"] == "owned":
        return "owned", 0
    left = int(r["trial_at"] + TRIAL_SECONDS - time.time())
    return ("trial", left) if left > 0 else ("expired", 0)


def _balance(uid):
    c = sqlite3.connect(_DB, timeout=10)
    try:
        r = c.execute("select balance from users where user_id=?", (uid,)).fetchone()
        return float(r[0] or 0) if r else 0.0
    finally:
        c.close()


def register(app):
    # ---------------- 商店 ----------------
    @app.get("/store", response_class=HTMLResponse)
    def _store():
        return HTMLResponse(_STORE_HTML, headers={"Cache-Control": "no-store"})

    @app.get("/api/themes")
    def _themes(u: str = ""):
        out = []
        for slug, name, fname, desc, price in THEMES:
            st, left = status_of(u, slug)
            out.append({"slug": slug, "name": name, "desc": desc,
                        "price": price, "state": st, "left": left,
                        "url": "/app/theme/" + slug})
        return {"ok": True, "balance": round(_balance(u), 2) if u else 0,
                "items": out}

    @app.post("/api/theme/trial")
    async def _trial(request: Request):
        d = await request.json()
        uid = (d.get("u") or "").strip()
        slug = (d.get("slug") or "").strip()
        if not uid or slug not in _THEME_MAP:
            return {"ok": False, "error": "参数不对"}
        if _THEME_MAP[slug][4] <= 0:
            return {"ok": True, "state": "free", "url": "/app/theme/" + slug}
        c = _conn()
        try:
            r = _row(c, uid, slug)
            if r and r["state"] == "owned":
                return {"ok": True, "state": "owned", "url": "/app/theme/" + slug}
            if r and r["trial_at"]:
                left = int(r["trial_at"] + TRIAL_SECONDS - time.time())
                if left > 0:
                    return {"ok": True, "state": "trial", "left": left,
                            "url": "/app/theme/" + slug}
                return {"ok": False, "error": "试用已经用过了，需要购买"}
            c.execute("""insert into theme_own(user_id, slug, state, trial_at)
                         values(?,?, 'trial', ?)
                         on conflict(user_id, slug) do update set state='trial', trial_at=excluded.trial_at""",
                      (uid, slug, int(time.time())))
            c.commit()
            return {"ok": True, "state": "trial", "left": TRIAL_SECONDS,
                    "url": "/app/theme/" + slug}
        finally:
            c.close()

    @app.post("/api/theme/buy")
    async def _buy(request: Request):
        d = await request.json()
        uid = (d.get("u") or "").strip()
        slug = (d.get("slug") or "").strip()
        if not uid or slug not in _THEME_MAP:
            return {"ok": False, "error": "参数不对"}
        price = _THEME_MAP[slug][4]
        if price <= 0:
            return {"ok": True, "state": "free", "url": "/app/theme/" + slug}
        c = _conn()
        try:
            c.execute("BEGIN IMMEDIATE")
            r = _row(c, uid, slug)
            if r and r["state"] == "owned":
                c.rollback()
                return {"ok": True, "state": "owned", "url": "/app/theme/" + slug}
            bal = c.execute("select balance from users where user_id=?", (uid,)).fetchone()
            if not bal:
                c.rollback()
                return {"ok": False, "error": "没有这个账号"}
            cur = float(bal[0] or 0)
            if cur < price:
                c.rollback()
                return {"ok": False, "error": "余额不够，还差 %.2f 元" % (price - cur)}
            c.execute("update users set balance = balance - ? where user_id=?", (price, uid))
            c.execute("""insert into theme_own(user_id, slug, state, bought_at)
                         values(?,?, 'owned', ?)
                         on conflict(user_id, slug) do update set state='owned',
                         bought_at=excluded.bought_at""",
                      (uid, slug, int(time.time())))
            c.commit()
            return {"ok": True, "state": "owned", "balance": round(cur - price, 2),
                    "url": "/app/theme/" + slug}
        except Exception as e:
            try:
                c.rollback()
            except Exception:
                pass
            return {"ok": False, "error": "扣费失败：%s" % e}
        finally:
            c.close()

    @app.get("/app/theme/{slug}")
    def _theme_page(slug: str, u: str = ""):
        t = _THEME_MAP.get(slug)
        if not t:
            return RedirectResponse("/app", status_code=302)
        name, fname, price = t[1], t[2], t[4]
        st, left = status_of(u, slug)
        if price > 0 and st not in ("free", "owned", "trial"):
            return HTMLResponse(_locked_html(slug, name, st), status_code=200,
                                headers={"Cache-Control": "no-store"})
        path = os.path.join(_THEME_DIR, fname)
        if not os.path.isfile(path):
            path = os.path.join(_APP_DIR, fname)
        try:
            with open(path, encoding="utf-8") as f:
                return HTMLResponse(f.read(), headers={"Cache-Control": "no-store"})
        except Exception as e:
            return HTMLResponse("<h1>主题文件读不到：%s</h1>" % e, status_code=500)


def _locked_html(slug, name, st):
    msg = "试用已经结束" if st == "expired" else "还没解锁"
    return """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>%s</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;
background:#f6f4ee;color:#22333a;font:15px/1.8 system-ui,"Microsoft YaHei",sans-serif}
.box{max-width:420px;padding:34px;border:1px solid #dcd9cd;border-radius:14px;background:#fff;text-align:center}
h1{font-size:20px;margin:0 0 10px}p{color:#5f7076;margin:6px 0 22px}
a{display:inline-block;padding:10px 22px;background:#37606b;color:#fff;border-radius:8px;text-decoration:none}
small{display:block;margin-top:16px;color:#98a3a0}</style></head><body>
<div class="box"><h1>「%s」%s</h1>
<p>去商店看看：先试用一天，或者按标价永久解锁。</p>
<a href="/store">打开商店</a>
<small>主题：%s</small></div></body></html>""" % (name, name, msg, slug)


_STORE_HTML = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>主题商店</title>
<style>
:root{--ink:#22333a;--dim:#5f7076;--line:#dedbd0;--paper:#f8f6f0;--sea:#37606b}
*{box-sizing:border-box}
body{margin:0;padding:36px 20px;background:var(--paper);color:var(--ink);
 font:15px/1.7 system-ui,"Microsoft YaHei",sans-serif}
.wrap{max-width:940px;margin:0 auto}
h1{font-size:24px;margin:0 0 6px}
.sub{color:var(--dim);margin:0 0 24px;font-size:13px}
.bal{float:right;font-size:13px;color:var(--dim)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:14px}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:18px 18px 16px}
.card h3{margin:0 0 4px;font-size:17px}
.card p{margin:0 0 14px;color:var(--dim);font-size:13px;min-height:40px}
.tag{font-size:12px;padding:2px 8px;border-radius:999px;border:1px solid var(--line);color:var(--dim)}
.tag.owned{color:#2f7a4d;border-color:#a9d6bb}
.tag.trial{color:#9a6b1f;border-color:#e2cfa4}
.acts{display:flex;gap:8px;margin-top:12px}
button{flex:1;padding:9px 10px;border-radius:8px;border:1px solid var(--sea);
 background:#fff;color:var(--sea);font:14px inherit;cursor:pointer}
button.primary{background:var(--sea);color:#fff}
button:disabled{opacity:.45;cursor:not-allowed}
.msg{margin-top:18px;font-size:13px;color:#a33}
</style></head><body><div class="wrap">
<h1>主题商店</h1>
<p class="sub">每个主题可以先试用一天；到期后按标价永久解锁（电台 3 元，邮局和车窗各 5 元）。余额不够会提示。</p>
<span class="bal" id="bal"></span>
<div class="grid" id="grid"></div>
<p class="msg" id="msg"></p>
</div>
<script>
var uid = new URLSearchParams(location.search).get("u") || localStorage.getItem("pn_uid") || "";
function el(t, c, x){ var e=document.createElement(t); if(c)e.className=c; if(x!==undefined)e.textContent=x; return e; }
function go(url){ location.href = url + (url.indexOf("?")<0 ? "?u=" + encodeURIComponent(uid) : "&u=" + encodeURIComponent(uid)); }
async function load(){
  var d = await (await fetch("/api/themes?u=" + encodeURIComponent(uid))).json();
  document.getElementById("bal").textContent = uid ? ("余额 " + d.balance + " 元") : "";
  var g = document.getElementById("grid"); g.innerHTML = "";
  d.items.forEach(function(it){
    var c = el("div","card");
    c.appendChild(el("h3",null,it.name));
    c.appendChild(el("p",null,it.desc));
    var st = it.state, tag = el("span","tag");
    if (st === "free")  tag.textContent = "免费";
    if (st === "none")  tag.textContent = "未拥有";
    if (st === "trial") tag.textContent = "试用中 · 剩 " + Math.ceil(it.left/3600) + " 小时", tag.className="tag trial";
    if (st === "expired") tag.textContent = "试用已结束";
    if (st === "owned") tag.textContent = "已拥有", tag.className="tag owned";
    c.appendChild(tag);
    var acts = el("div","acts");
    var use = el("button","primary","用这个");
    use.onclick = function(){ go(it.url); };
    acts.appendChild(use);
    if (it.price > 0 && st !== "owned"){
      var buy = el("button",null,"买 " + it.price + " 元");
      buy.onclick = async function(){
        if (!confirm("确认花 " + it.price.toFixed(2) + " 元永久解锁「" + it.name + "」？")) return;
        var r = await (await fetch("/api/theme/buy", {method:"POST",
          headers:{"Content-Type":"application/json"},
          body: JSON.stringify({u:uid, slug:it.slug})})).json();
        if (!r.ok){ document.getElementById("msg").textContent = r.error || "没买成"; }
        else { go(r.url); }
      };
      acts.appendChild(buy);
    }
    if (st === "none" && it.price > 0){
      var tr = el("button",null,"试用一天");
      tr.onclick = async function(){
        var r = await (await fetch("/api/theme/trial", {method:"POST",
          headers:{"Content-Type":"application/json"},
          body: JSON.stringify({u:uid, slug:it.slug})})).json();
        if (!r.ok){ document.getElementById("msg").textContent = r.error || "试用没开成"; return; }
        go(r.url);
      };
      acts.appendChild(tr);
    }
    c.appendChild(acts);
    g.appendChild(c);
  });
}
load();
</script></body></html>"""
