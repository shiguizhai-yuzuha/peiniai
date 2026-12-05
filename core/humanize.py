# -*- coding: utf-8 -*-
"""拟人化：把模型不小心说漏的“系统词”洗掉。

背景：角色 prompt 允许用括号写动作（「（想了想）」），
但小模型有时候会写成「（迅速在记忆库里搜索）」——形式对，内容露馅。

两条规则：
  ①  括号里出现系统词 → 整段括号删掉（这种动作本来就不该出现）
  ②  括号外出现系统词 → 换成人的说法

开销为零：纯字符串处理，不调模型。
开关：环境变量 PEINI_HUMANIZE=0 可关掉。
"""

import os
import re

ENABLED = os.getenv("PEINI_HUMANIZE", "1").strip() not in ("0", "false", "False", "off")

# 露馅的词（长的放前面，避免“语言模型”被“模型”先切走）
META_WORDS = [
    "记忆数据库", "记忆库", "数据库", "知识库",
    "语言模型", "大模型", "模型", "神经网络",
    "系统提示", "提示词", "prompt", "API",
    "后台", "程序", "代码里", "算法",
    "检索", "召回", "机器人", "人工智能", "AI 助手", "AI助手", "语言模型",
    "收回上一条", "表示收回", "[[RECALL]]", "也可以只回",
]

# 括号外命中时，换成这些
HUMAN_WORDS = {
    "记忆数据库": "记忆", "记忆库": "记忆", "数据库": "记忆", "知识库": "记忆",
    "系统提示": "规矩", "提示词": "规矩", "prompt": "规矩",
    "语言模型": "人", "大模型": "人", "模型": "人", "神经网络": "人",
    "人工智能": "人", "AI助手": "人", "AI 助手": "人", "机器人": "人",
    "代码里": "我这儿", "程序": "我", "后台": "里面", "算法": "习惯",
    "检索": "想", "召回": "想起", "API": "线",
}

# 括号：中文（）和英文()，内容不含嵌套
_PAREN = re.compile(r"[（(][^（）()]{0,40}[）)]")


def _hit(text: str):
    for w in META_WORDS:
        if w in text:
            return w
    return ""


# 训练数据里学来的高频句（LoRA 过拟合时会反复吐）
OVERFIT_PHRASES = ("然后就听到", "的声音", "被重复说了两次", "在你的记录里")


def has_meta(text: str) -> bool:
    return bool(ENABLED and text and _hit(text))


def _drop_overfit(text: str) -> str:
    """整句删掉含过拟合模板的句子。"""
    if not text:
        return text
    parts = re.split(r"(?<=[。！？…—])", text)
    kept = [p for p in parts if p and not any(x in p for x in OVERFIT_PHRASES)]
    return "".join(kept).strip()


def _dedupe_sentences(text: str) -> str:
    """相邻重复的句子只留第一句（小模型最典型的复读）。"""
    if not text:
        return text
    parts = [p for p in re.split(r"(?<=[。！？…])", text) if p]
    out = []
    for p in parts:
        core = re.sub(r"[（(][^）)]*[）)]", "", p)
        core = re.sub(r"[\s。！？…，、：]", "", core)
        if out:
            prev = re.sub(r"[（(][^）)]*[）)]", "", out[-1])
            prev = re.sub(r"[\s。！？…，、：]", "", prev)
            if core and prev and (core == prev or core in prev or prev in core):
                continue
        out.append(p)
    return "".join(out)


def _strip_instruction_echo(text: str) -> str:
    """小模型会把提示词里的用法说明原样吐出来，整句删掉。"""
    if not text:
        return text
    bad_marks = ("[[RECALL]]", "收回上一条", "表示收回", "也可以只回")
    # 按句切，含标记的句子丢弃
    parts = re.split(r"(?<=[。！？\n])", text)
    kept = [p for p in parts if p and not any(m in p for m in bad_marks)]
    out = "".join(kept).strip()
    return out


def _fix_brackets(text: str) -> str:
    """修括号：连续括号合并、不配对的右括号删掉、缺右括号的补上。"""
    if not text:
        return text
    # ）） )) 合并成一个
    text = re.sub(r"[）)]{2,}", "）", text)
    # 逐字符配平
    out = []
    depth = 0
    for ch in text:
        if ch in "（(":
            depth += 1
            out.append("（")
        elif ch in "）)":
            if depth > 0:
                depth -= 1
                out.append("）")
            # depth==0 的孤立右括号：丢弃
        else:
            out.append(ch)
    while depth > 0:
        out.append("）")
        depth -= 1
    return "".join(out)


def scrub(text: str) -> str:
    """返回洗过的文本；没命中就原样返回。"""
    if not ENABLED or not text:
        return text

    def _drop_bad_paren(m):
        s = m.group(0)
        return "" if _hit(s) else s

    out = _PAREN.sub(_drop_bad_paren, text)

    for bad, good in HUMAN_WORDS.items():
        if bad in out:
            out = out.replace(bad, good)

    out = _drop_overfit(out)
    out = _dedupe_sentences(out)
    out = _strip_instruction_echo(out)
    out = _fix_brackets(out)

    # 删括号之后可能留下空行或多余空格
    # 开头结尾孤立的引号、括号残留
    out = re.sub(r"^[\s”\u2019\"\'）)]+", "", out)
    out = re.sub(r"[\s“\u2018\"\'（(]+$", "", out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()
