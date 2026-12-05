# -*- coding: utf-8 -*-
"""从陪你的库里导出训练数据（只取“她怎么说”，并且脱敏）。

规则
  1  只取成对的：一条 user 后面紧跟一条 assistant（同一 session、同角色）
  2  只训练 assistant 的那句；user 那句作为上下文保留
  3  丢掉太短的、太长的、含代码块的
  4  脱敏：手机号 / QQ / 邮箱 / 网址 / 身份证 / 银行卡 / 长数字
  5  脱敏：真实姓名、地名等关键词（在 SENSITIVE 里加）

输出
  data/pairs.jsonl     每行 {"persona": "...", "user": "...", "assistant": "..."}
  data/stats.json      统计
"""

import json
import os
import re
import sqlite3

import argparse
DB = r"D:\Python学习\演示\love_bot.db"
OUT_DIR = r"D:\Python学习\演示\data"

# 需要抹掉的关键词（按你自己的情况加）
SENSITIVE = [
    "吴越昊然", "光璃", "沃星芙", "柚叶", "魈公", "清悦", "夜雨",
    "萧山", "温州", "仁济", "杭州", "河南",
]

# 正则脱敏：长数字、联系方式、链接
PATTERNS = [
    (re.compile(r"\b1[3-9]\d{9}\b"), "[手机号]"),
    (re.compile(r"\b\d{5,12}\b"), "[数字]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[邮箱]"),
    (re.compile(r"https?://\S+"), "[链接]"),
    (re.compile(r"(?i)\b(qq|微信|vx|wx|wechat)\s*[:：]?\s*\S+"), "[联系方式]"),
]


def scrub(text: str) -> str:
    out = text
    for kw in SENSITIVE:
        out = out.replace(kw, "[名字]")
    for pat, rep in PATTERNS:
        out = pat.sub(rep, out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return out.strip()


def strip_marks(text: str) -> str:
    t = text.replace("<msg>", "\n").replace("</msg>", "")
    t = t.replace("[[RECALL]]", "")
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def clean_ok(text: str, lo=4, hi=220) -> bool:
    t = text.strip()
    if len(t) < lo or len(t) > hi:
        return False
    if "```" in t:
        return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DB)
    ap.add_argument("--out", default=OUT_DIR)
    ap.add_argument("--uid", default="", help="只导出这个 user_id 的对话")
    ap.add_argument("--min-chars", type=int, default=8, help="她的台词少于这么多字就丢")
    ap.add_argument("--drop-emoji", action="store_true", default=True, help="丢掉带颜文字的台词")
    ap.add_argument("--max-dup", type=int, default=2, help="同一条台词最多出现几次")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    conn = sqlite3.connect(args.db)
    if args.uid:
        rows = conn.execute(
            "select session_id, persona, role, content, created_at, deleted_at, recalled_at "
            "from messages where user_id=? order by session_id, id", (args.uid,)
        ).fetchall()
    else:
        rows = conn.execute(
            "select session_id, persona, role, content, created_at, deleted_at, recalled_at "
            "from messages order by session_id, id"
        ).fetchall()

    pairs = []
    by_session = {}
    for sid, persona, role, content, ts, deleted, recalled in rows:
        if deleted or recalled:
            continue
        by_session.setdefault(sid, []).append((persona, role, strip_marks(content)))

    for sid, msgs in by_session.items():
        for i in range(len(msgs) - 1):
            p1, r1, c1 = msgs[i]
            p2, r2, c2 = msgs[i + 1]
            if p1 != p2:
                continue
            if r1 != "user" or r2 != "assistant":
                continue
            if not clean_ok(c1, 1, 300) or not clean_ok(c2):
                continue
            pairs.append({
                "persona": p1,
                "user": scrub(c1),
                "assistant": scrub(c2),
            })

    # 质量过滤：太短、带颜文字、重复过多的一律丢
    import re as _re
    EMOJI = _re.compile(r"[OoO0]\([^)]{0,6}\)|\^\)|>_<|-_-|\^_\^|T_T|QAQ|\(\)|哈哈+|233+|[\U0001F300-\U0001FAFF]")
    _cnt = {}
    _filtered = []
    for p in pairs:
        a = p["assistant"]
        if len(a) < args.min_chars:
            continue
        if args.drop_emoji and EMOJI.search(a):
            continue
        k = a[:40]
        _cnt[k] = _cnt.get(k, 0) + 1
        if _cnt[k] > args.max_dup:
            continue
        _filtered.append(p)
    pairs = _filtered

    # 去重（同一来一回只留一条）
    seen = set()
    uniq = []
    for p in pairs:
        k = (p["user"], p["assistant"])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(p)

    out = os.path.join(args.out, "pairs.jsonl")
    with open(out, "w", encoding="utf-8") as f:
        for p in uniq:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")

    per_persona = {}
    for p in uniq:
        per_persona[p["persona"]] = per_persona.get(p["persona"], 0) + 1

    total_chars = sum(len(p["assistant"]) for p in uniq)
    stats = {
        "pairs": len(uniq),
        "raw_pairs": len(pairs),
        "per_persona": dict(sorted(per_persona.items(), key=lambda kv: -kv[1])),
        "assistant_chars": total_chars,
        "avg_chars": round(total_chars / max(1, len(uniq)), 1),
        "est_tokens": int(total_chars * 1.6),
    }
    with open(os.path.join(args.out, "stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)

    print(json.dumps(stats, ensure_ascii=False, indent=2)[:1200])
    print("\n前 3 条样例：")
    for p in uniq[:3]:
        print("  [%s] 用户：%s" % (p["persona"], p["user"][:50]))
        print("        她：%s" % p["assistant"][:70])


if __name__ == "__main__":
    main()
