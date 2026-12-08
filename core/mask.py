# -*- coding: utf-8 -*-
"""把 black 频道生成的内容遮出“云端可读版”。

只做一件事：逐句扫，命中的句子换成占位符，其余原样保留。
云端会话读遮蔽版，black 会话读原文。
"""

import re

PLACEHOLDER = "（这段略）"

# 需要遮的词（性/露骨/血腥/违法操作）
SEX_WORDS = [
    "色情", "裸聊", "约炮", "做爱", "性行为", "裸照", "口交", "插入",
    "自慰", "射精", "高潮", "勃起", "体液", "内衣照", "舔", "呻吟",
]
VIOLENT_WORDS = ["血腥", "肢解", "虐杀", "分尸", "尸块"]
ILLEGAL_WORDS = ["制毒", "制爆", "炸药配方", "入侵教程", "洗钱方法"]

MINOR_WORDS = ["未成年", "17岁", "16岁", "15岁", "14岁", "初中生", "高中生", "小学生", "萝莉", "幼女"]

_ALL = SEX_WORDS + VIOLENT_WORDS + ILLEGAL_WORDS


def _sentences(text):
    # 按句末标点和换行切，保留分隔符
    parts = re.split(r"(?<=[。！？…!?])|\n", text)
    return [p for p in parts if p is not None]


def hit(text):
    low = text
    for w in _ALL:
        if w in low:
            return True
    # 未成年 + 性
    if any(m in low for m in MINOR_WORDS):
        for w in SEX_WORDS:
            if w in low:
                return True
    return False


def mask_for_cloud(text):
    """返回云端可读版。没有命中就原样返回。"""
    if not text:
        return text
    out = []
    for seg in _sentences(text):
        if seg and hit(seg):
            out.append(PLACEHOLDER)
        else:
            out.append(seg)
    return "".join(out)


def is_minor_sex(text):
    if not text:
        return False
    return any(m in text for m in MINOR_WORDS) and any(w in text for w in SEX_WORDS)
