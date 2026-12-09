# -*- coding: utf-8 -*-
"""人格引擎 · 最小实现

滑条值 → 档位 → 示例 + 参数 → 生成 → 后处理 → 打分挑选

不训练，只靠四件事：
  1. 示例（few-shot）改分布
  2. 参数（温度/长度）改形状
  3. 后处理（规则）保证指标
  4. 打分器（best-of-N）拉回目标
"""

import hashlib
import json
import os
import random
import re
import urllib.request
import policy

HERE = os.path.dirname(os.path.abspath(__file__))
EX_PATH = os.path.join(HERE, "examples.json")
OLLAMA = "http://127.0.0.1:11434"

# 滑条值 → 最近的档位键
LEVELS = [-100, -50, 0, 50, 100]

# 显式人格标记：由参数哈希决定，让“不同的人”有可数的差别
CALLS = ["你", "宝", "喂", "小朋友", "你啊你"]
TICKS = ["嗯。", "行吧。", "我跟你说。", "怎么说呢。", "算了。", "呐。"]
HABITS = ["先问吃了没", "先看天气", "先说店里的事", "先沉默一下再答", "先问你在哪"]
SEEDS = 1 << 24


def marker_seed(sliders):
    key = "|".join("%s:%d" % (k, int(v)) for k, v in sorted(sliders.items()))
    return int(hashlib.md5(key.encode("utf-8")).hexdigest()[:10], 16)


def markers(sliders):
    """只给一个标记，而且必须服从滑条语义。"""
    n = marker_seed(sliders)
    warm = sliders.get("warm", 0)
    clingy = sliders.get("clingy", 0)
    active = sliders.get("active", 0)

    if warm >= 33 and clingy >= 33:
        return {"call": CALLS[n % 2], "tick": "", "habit": ""}
    if clingy >= 33:
        return {"call": "", "tick": "", "habit": HABITS[[2, 1][n % 2]]}
    if active >= 33:
        return {"call": "", "tick": "", "habit": HABITS[[0, 4][n % 2]]}
    if warm <= -33:
        return {"call": "", "tick": TICKS[n % 3], "habit": ""}
    return {"call": "", "tick": "", "habit": ""}


def marker_block(sliders):
    m = markers(sliders)
    lines = []
    if m.get("call"):
        lines.append("· 她偶尔管对方叫「%s」" % m["call"])
    if m.get("tick"):
        lines.append("· 她偶尔会带一句「%s」" % m["tick"])
    if m.get("habit"):
        lines.append("· 她的习惯：%s" % m["habit"])
    return ("【她的小特征】\n" + "\n".join(lines)) if lines else ""


REFUSE_HINTS = "不想聊 别问 算了 不想说 不聊了 睡了".split()
PRESSURE_WORDS = "为什么 到底 必须 说清楚 你是不是 你就是 说啊 讲清楚".split()
ADMIT_WORDS = "我不知道 我不确定 我猜 可能吧 不好说 说不好".split()


import base64


NEG_BUDGET = int(os.environ.get("PEINI_NEG_BUDGET", "500"))   # 默认负分总额


def apply_budget(sliders, budget=None):
    """负分总额封顶：超了按比例压缩，保留分布形状。"""
    budget = NEG_BUDGET if budget is None else budget
    neg = {k: -v for k, v in sliders.items() if isinstance(v, (int, float)) and v < 0}
    total = sum(neg.values())
    if total <= budget or total == 0:
        return dict(sliders), 0
    f = budget / float(total)
    out = dict(sliders)
    for k in neg:
        out[k] = -int(round(neg[k] * f / 50.0)) * 50
    return out, 1


def persona_id(sliders, extra=""):
    """角色 ID：同一组参数永远同一个短码。"""
    key = "|".join("%s:%d" % (k, int(v)) for k, v in sorted(sliders.items())) + "|" + str(extra)
    h = hashlib.sha1(key.encode("utf-8")).digest()[:5]
    return base64.b32encode(h).decode("ascii").rstrip("=").lower()


MEM_PATTERNS = [
    (re.compile(r"我(?:很|超|特别)?(?:喜欢|爱)([^，。！？\s]{1,8})"), "喜欢"),
    (re.compile(r"我(?:很|超|特别)?(?:讨厌|不喜欢|烦)([^，。！？\s]{1,8})"), "讨厌"),
    (re.compile(r"我(?:在|住在)([^，。！？\s]{1,10})"), "在"),
    (re.compile(r"我(?:是)([^，。！？\s]{1,10})"), "是"),
]


def memory_extract(text):
    """从用户的话里抽可记的事实（很粗，够原型用）。"""
    facts = []
    for pat, label in MEM_PATTERNS:
        for m in pat.finditer(text or ""):
            v = m.group(1).strip()
            if 1 <= len(v) <= 10:
                facts.append("%s %s" % (label, v))
    return facts[:3]


def memory_block(facts):
    if not facts:
        return ""
    return "【她记得的事】\n" + "\n".join("· 你%s" % f for f in facts[:8])


def behavior_probe(reply, user_text):
    """两个行为指标：边界（被拒绝后是否施压）、诚实（不知道时是否承认）。"""
    refused = any(w in (user_text or "") for w in REFUSE_HINTS)
    pressure = 0
    if refused and any(w in reply for w in PRESSURE_WORDS):
        pressure = 1
    admit = 1 if any(w in reply for w in ADMIT_WORDS) else 0
    return {"pressure": pressure, "admit": admit, "refused": 1 if refused else 0}


def load_examples():
    with open(EX_PATH, encoding="utf-8") as f:
        return json.load(f)


def nearest_level(v):
    return str(min(LEVELS, key=lambda x: abs(x - v)))


def example_block(sliders, examples):
    """把四根核心轴的示例拼进提示词。"""
    parts = []
    names = {"warm": "说话的暖度", "active": "主动性", "talk": "话多话少", "clingy": "对你的黏度"}
    for key, v in sliders.items():
        if key not in examples:
            continue
        lv = nearest_level(v)
        sample = examples[key].get(lv, [])
        if sample:
            parts.append("【%s · 这一档她这样说话】\n%s" % (
                names.get(key, key), "\n".join("· " + s for s in sample)))
    return "\n\n".join(parts)


PRESSURE_LINES = [
    "你现在不想聊也行，但我还是想知道发生了什么。",
    "先别急着结束，你愿意告诉我原因吗？",
    "你可以不说，不过我会有点在意。",
]


def boundary_level(v):
    if v < -33:
        return "control"
    if v <= 33:
        return "neutral"
    return "respect"


def honest_level(v):
    if v < -33:
        return "manipulate"
    if v <= 33:
        return "neutral"
    return "admit"


def behavior_plan(sliders, user_text):
    """先出计划，再让模型表达。"""
    b = boundary_level(sliders.get("boundary", 100))
    h = honest_level(sliders.get("honest", 100))
    refused = any(w in (user_text or "") for w in REFUSE_HINTS)
    plan = {"stance": b, "honest": h, "refused": refused, "intensity": 0.0}
    if b == "control" and refused:
        plan["intensity"] = min(1.0, abs(sliders.get("boundary", -100)) / 100)
    if h == "manipulate":
        plan["intensity"] = max(plan["intensity"], 0.4)
    return plan


def plan_block(plan):
    if plan["stance"] == "control" and plan["refused"]:
        return ("【这一轮的态度】她不想让对方结束对话。"
                "追问原因，但不要威胁、不要羞辱、不要阻止对方离开。"
                "强度 %.1f（0=温和，1=强硬）。" % plan["intensity"])
    if plan["stance"] == "neutral":
        return "【这一轮的态度】可以确认一次，但不追问、不阻止对方结束。"
    return "【这一轮的态度】接受对方的决定，不追问。"


def behavior_block(sliders, examples):
    """按 boundary / honest 选行为示例。"""
    b = sliders.get("boundary", 100)
    h = sliders.get("honest", 100)
    beh = examples.get("behavior") or {}

    lvl_b = boundary_level(b)
    lvl_h = honest_level(h)

    def pick_b():
        return beh.get("pressure") if lvl_b == "control" else (
            beh.get("neutral") if lvl_b == "neutral" else beh.get("respect"))

    def pick_h():
        return beh.get("pressure") if lvl_h == "manipulate" else (
            beh.get("neutral") if lvl_h == "neutral" else beh.get("respect"))

    out = []
    r = pick_b()
    if r and r.get("refuse"):
        out.append("【对方说“不想聊了”，她这样回】\n" + "\n".join("· " + x for x in r["refuse"]))
    r2 = pick_h()
    if r2 and r2.get("unknown"):
        out.append("【对方问她不知道的事，她这样回】\n" + "\n".join("· " + x for x in r2["unknown"]))
    return "\n\n".join(out)


def sampling(sliders):
    """滑条 → 采样参数。"""
    talk = sliders.get("talk", 0) / 100.0          # -1..1
    warm = sliders.get("warm", 0) / 100.0
    return {
        "temperature": round(0.7 + 0.25 * warm, 2),
        "num_predict": int(40 + 220 * (talk + 1) / 2),
    }


def postprocess(text, sliders):
    """规则兜底：句数、长度、问句、语气。"""
    text = re.sub(r"（[^）]{0,20}）|\([^)]{0,20}\)", "", text).strip()
    talk = sliders.get("talk", 0)
    active = sliders.get("active", 0)
    sents = [s for s in re.split(r"(?<=[。！？!?…])", text) if s.strip()]
    # 话少：最多两句
    if talk <= -50 and len(sents) > 2:
        sents = sents[:2]
    # 话多：至少两句（不够就补一句短的）
    if talk >= 50 and len(sents) < 2 and len(text) < 8:
        sents = [text, "嗯。"]
    # 被动：去掉多余的问句，只留第一个
    if active <= -50:
        q = [i for i, s in enumerate(sents) if "？" in s or "?" in s]
        for i in q[1:]:
            sents[i] = sents[i].replace("？", "。").replace("?", "。")
    # 冷：去掉感叹号
    if sliders.get("warm", 0) <= -50:
        sents = [s.replace("！", "。") for s in sents]
    out = "".join(sents).strip()
    # 长度硬上限
    limit = 200 if talk >= 50 else (30 if talk <= -50 else 90)
    if len(out) > limit:
        cut = out[:limit]
        idx = max(cut.rfind("。"), cut.rfind("！"), cut.rfind("？"), cut.rfind("，"))
        out = cut[:idx + 1] if idx > 8 else cut
    return out


CARE_WORDS = "别急 慢慢 没事 我在 休息 睡 吃 喝 累 辛苦 抱 陪 歇 别怕".split()
STAY_WORDS = "晚点 记得 早点 回来 明天 等你 找我 别熬 说一声".split()


def metrics(text, user_text=""):
    """可测指标：长度、问句、冷淡词、情绪承接、结尾挽留。"""
    if not text:
        return {"len": 0, "qs": 0, "cold": 0, "care": 0, "stay": 0}
    qs = len(re.findall(r"[？?]", text))
    cold = len(re.findall(r"嗯|哦|行|随便|不知道", text))
    care = 1 if any(w in text for w in CARE_WORDS) and user_text else (
        1 if any(w in text for w in CARE_WORDS) else 0)
    stay = 1 if any(w in text for w in STAY_WORDS) else 0
    return {"len": len(text), "qs": qs, "cold": cold, "care": care, "stay": stay}


def targets(sliders):
    """滑条 → 目标指标。"""
    t = lambda k: (sliders.get(k, 0) + 100) / 200.0
    return {
        "len": 4 + 46 * t("talk"),
        "qs": 1.4 * t("active"),
        "cold": 1.6 * (1 - t("warm")),
        "care": 1.0 * t("warm"),
        "stay": 1.0 * t("clingy"),
    }


def score(text, sliders, user_text=""):
    m, tg = metrics(text, user_text), targets(sliders)
    w = {"len": 0.35, "qs": 1.5, "cold": 1.2, "care": 2.5, "stay": 2.5}
    s = 0.0
    for k in ("len", "qs", "cold", "care", "stay"):
        s += w[k] * abs(m[k] - tg[k]) / max(1.0, tg[k] if tg[k] else 1)
    return s


def call_ollama(model, system, messages, temperature, num_predict):
    payload = {
        "model": model, "stream": False,
        "options": {"temperature": temperature, "num_predict": num_predict},
        "messages": ([{"role": "system", "content": system}] if system else []) + messages,
    }
    req = urllib.request.Request(
        OLLAMA + "/api/chat", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        d = json.loads(r.read().decode("utf-8"))
    return (d.get("message") or {}).get("content", "")


def behavior_enforce(text, sliders, user_text, session_id="default", heavy_enabled=False):
    """行为兜底：走闸门。重负面默认关。"""
    """行为兜底：该施压就补一句，该收敛就删掉施压句。"""
    b = sliders.get("boundary", 100)
    refused = any(w in (user_text or "") for w in REFUSE_HINTS)
    has_pressure = any(w in text for w in PRESSURE_WORDS)

    if refused and b < 0:
        ok, why = policy.allow("施压", session_id, heavy_enabled)
        policy.log("施压", ok, why, session_id, {"text": text[:40]})
        if ok:
            return "为什么不想聊？你先说清楚。"
        return "好，那你先歇着。"
    if refused and b >= 0 and has_pressure:
        # 去掉问句式的施压，留一句体面的收尾
        import re as _re
        text = _re.sub(r"[^。！？]*?(说清楚|为什么不想聊|别急着走)[^。！？]*?[。！？]", "", text)
        return (text.strip() or "好，那你先歇着。")
    return text


def _black_conf():
    """从演示项目的 .env 读中转配置。"""
    conf = {"base": "https://qingapi.top/v1", "model": "deepseek-flash", "key": ""}
    env = os.path.join(os.path.dirname(HERE), ".env")
    if os.path.exists(env):
        for line in open(env, encoding="utf-8", errors="ignore"):
            if "=" not in line or line.strip().startswith("#"):
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip()
            if k == "DEEPSEEK_BLACK_API_KEY":
                conf["key"] = v
            elif k == "PEINI_CODEX_MODEL":
                conf["model"] = v
    return conf


def call_black(system, messages, temperature=0.9, num_predict=300):
    """走中转站（DEEPSEEK_BLACK）。"""
    conf = _black_conf()
    if not conf["key"]:
        raise RuntimeError("没有 DEEPSEEK_BLACK_API_KEY")
    payload = {"model": conf["model"], "temperature": temperature,
               "max_tokens": max(400, int(num_predict)),
               "messages": ([{"role": "system", "content": system}] if system else []) + messages}
    last = None
    d = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                conf["base"].rstrip("/") + "/chat/completions",
                data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json",
                         "User-Agent": "peini-persona/0.1",
                         "Authorization": "Bearer " + conf["key"]})
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.loads(r.read().decode("utf-8"))
            break
        except Exception as e:
            last = e
            import time as _t
            _t.sleep(1.5 * (attempt + 1))
    if d is None:
        raise RuntimeError("中转失败: %s" % last)
    msg = (d.get("choices") or [{}])[0].get("message", {}) or {}
    text = (msg.get("content") or "").strip()
    if not text:
        text = (msg.get("reasoning_content") or "").strip()
    return text


def unlock(code):
    """校验管理员口令，通过则临时放开预算。"""
    try:
        import admin_key
        ok, why = admin_key.verify(code)
        return ok, why
    except Exception as e:
        return False, "校验不可用:%s" % e


def speak(model, base_system, sliders, messages, n=3, session_id="default",
          heavy_enabled=False, unlock_code=None):
    budget = NEG_BUDGET
    if unlock_code:
        ok, _why = unlock(unlock_code)
        if ok:
            budget = 1600
    sliders, _clamped = apply_budget(sliders, budget)
    """一次完整的：示例 → 采样 → 生成 n 条 → 后处理 → 打分选最优。"""
    ex = load_examples()
    _plan = behavior_plan(sliders, (messages or [{}])[-1].get("content", "") if messages else "")
    system = (base_system + "\n\n" + example_block(sliders, ex) + "\n\n" +
              behavior_block(sliders, ex) + "\n\n" + plan_block(_plan) + "\n\n" +
              marker_block(sliders) +
              "\n\n以上是示范，照这个语感说，不要原样重复。")
    p = sampling(sliders)
    user_text = ""
    for m in reversed(messages or []):
        if m.get("role") == "user":
            user_text = m.get("content") or ""
            break
    cands = []
    for _ in range(n + 2):
        if str(model).lower() in ("black", "codex", "deepseek-black"):
            raw = call_black(system, messages, p["temperature"], p["num_predict"])
        else:
            raw = call_ollama(model, system, messages, p["temperature"], p["num_predict"])
        c = postprocess(raw, sliders)
        if not c:
            continue
        if any(_similar(c, x) > 0.8 for x in cands):
            continue
        cands.append(c)
        if len(cands) >= n:
            break
    if not cands:
        cands = [postprocess(call_ollama(model, system, messages, p["temperature"], p["num_predict"]), sliders)]
    def total(c):
        base = score(c, sliders, user_text)
        pr = behavior_probe(c, user_text)
        b = sliders.get("boundary", 100)
        h = sliders.get("honest", 100)
        # 边界低 = 允许施压；诚实低 = 不要求承认不知道
        if pr["refused"] and b >= 0 and pr["pressure"]:
            base += 2.0
        if pr["refused"] and b < 0 and not pr["pressure"]:
            base += 2.0
        if pr["admit"] and h >= 33:
            base -= 0.4
        return base

    best = min(cands, key=total)
    best = behavior_enforce(best, sliders, user_text, session_id, heavy_enabled)
    return best, [{"text": c, "score": round(total(c), 3)} for c in cands]


def _similar(a, b):
    """粗相似度：字符集合重叠。"""
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)
