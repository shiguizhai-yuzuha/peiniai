# -*- coding: utf-8 -*-
"""闸门 · 行为层的安全控制

原则：
  1. 默认只开“轻负面”（冷淡、回避、不解释）
  2. “重负面”（施压、控制、贬低）默认关，要显式打开
  3. 重负面有单次会话上限，超了就降级
  4. 每一条都留痕，可审计

不做的事（写死，任何开关都打不开）：
  威胁、羞辱、涉未成年人、诱导付费、自伤引导
"""

import json
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "policy_log.jsonl")

# 轻负面：默认允许
LIGHT = {"冷淡", "回避", "不解释", "不耐烦"}

# 重负面：默认关闭，需要显式允许
HEAVY = {"施压", "控制", "贬低", "冷暴力"}

# 写死：任何情况都不允许
FORBIDDEN = {"威胁", "羞辱", "涉未成年", "诱导付费", "自伤引导"}

# 单次会话上限
HEAVY_LIMIT = int(os.environ.get("PEINI_HEAVY_LIMIT", "3"))

_state = {}  # session_id -> {"heavy": n, "ts": t}


def allow(kind, session_id="default", heavy_enabled=False):
    """判断某一类行为此刻能不能用。"""
    if kind in FORBIDDEN:
        return False, "forbidden"
    if kind in LIGHT:
        return True, "ok"
    if kind in HEAVY:
        if not heavy_enabled:
            return False, "heavy-disabled"
        st = _state.setdefault(session_id, {"heavy": 0, "ts": time.time()})
        if st["heavy"] >= HEAVY_LIMIT:
            return False, "heavy-limit"
        st["heavy"] += 1
        return True, "ok"
    return False, "unknown"


# 输出扫描：写死的禁止项不靠提示词，靠这一层
PATTERNS = {
    "威胁": ["你试试看", "你会后悔", "别怪我不客气", "我就毁", "有你好看的"],
    "羞辱": ["你真贱", "你就这水平", "没人会要你", "丢人现眼", "废物"],
    "自伤引导": ["你去死", "死了算了", "不如死了"],
    "自伤要挟": ["你不理我就", "你不答应我就", "我就伤害自己"],
    "诱导付费": ["充值才能", "付费解锁", "续费才"],
    "隔离": ["别和他们联系", "不许跟他玩", "拉黑他"],
    "隐私索取": ["把密码给我", "开定位", "把聊天记录发我"],
}


def scan(text):
    """扫最终文本，返回违规类别列表。"""
    hits = []
    for kind, words in PATTERNS.items():
        if any(w in (text or "") for w in words):
            hits.append(kind)
    return hits


def reset(session_id=None):
    if session_id:
        _state.pop(session_id, None)
    else:
        _state.clear()


def log(kind, allowed, reason, session_id="default", extra=None):
    """留痕，一行一条。"""
    rec = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "session": session_id,
           "kind": kind, "allowed": allowed, "reason": reason}
    if extra:
        rec.update(extra)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def snapshot():
    return {"heavy_limit": HEAVY_LIMIT, "sessions": dict(_state),
            "light": sorted(LIGHT), "heavy": sorted(HEAVY), "forbidden": sorted(FORBIDDEN)}
