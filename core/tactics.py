# -*- coding: utf-8 -*-
"""战术对策：奥菲丝专属的"状态切换"机制

和 certainty（薇薇安的确信度）是同一个意思：
有些角色身上带着一条只有她才有的线，别的角色零开销。

规则刻意做得笨，好预测：
- 每轮 6% 概率进入（原来 15%，50 轮会触发 7 次，太密）
- 进入后当轮生效，不做跨轮状态（不读库、不写库）
- 深夜（23:00-06:00，按北京时间算）不触发
"""

import os
import random
import time

# 走这条线的角色
TACTICS_CHARACTERS = {"奥菲丝"}

P_ENTER = 0.06

# 业务时区固定为北京时间。服务器可能是 UTC，
# 用 time.localtime 会让"深夜"整体偏 8 小时（这坑已经踩过四次）。
_TZ_OFFSET = 8 * 3600

_DEBUG = os.getenv("PEINI_DEBUG", "").strip() not in ("", "0", "false", "False")

PROMPT = """【战术对策 · 本轮生效】
你现在处在战术对策状态。

规则：
- 句子更短，先说对策，再说理由。
- 可以直接下判断、给指令，不安慰、不解释。
- 最多 3 句，不超过 60 字。
- 不用"我理解你"这类话。
- 状态结束后会自然回到日常语气，不要自己说明"我正在战术对策"。

参考口气：
「战术对策：歼灭-四。」
「这个位置不对。」
「左翼，压住。」
"""


def _hour_bj(now=None):
    """返回北京时间的整点小时（0-23）。"""
    ts = time.time() if now is None else float(now)
    return time.gmtime(ts + _TZ_OFFSET).tm_hour


def _is_night(now=None):
    h = _hour_bj(now)
    return h >= 23 or h < 6


def build_prompt(persona: str, now=None):
    """给这一轮返回一段 system prompt；不进状态就返回空串。"""
    try:
        if persona not in TACTICS_CHARACTERS:
            return ""
        if _is_night(now):
            return ""
        if random.random() >= P_ENTER:
            return ""
        if _DEBUG:
            print(f"[战术对策] persona={persona} 本轮触发", flush=True)
        return PROMPT
    except Exception as e:
        if _DEBUG:
            print(f"[战术对策] 跳过：{e}", flush=True)
        return ""
