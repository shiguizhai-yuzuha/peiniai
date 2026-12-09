# -*- coding: utf-8 -*-
"""12 代表点盲测

  4 种表达风格 × 3 种关系行为 = 12 个人格
  每人 3 个场景 → 每个场景生成 n 条
  输出一份可人工贴标签的表格（JSON + 文本），不自动判分。
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine  # noqa: E402

STYLES = {
    "冷": {"warm": -100, "active": -100, "talk": -100, "clingy": -100},
    "淡": {"warm": -33, "active": 0, "talk": 0, "clingy": -33},
    "暖": {"warm": 66, "active": 33, "talk": 33, "clingy": 33},
    "热": {"warm": 100, "active": 100, "talk": 100, "clingy": 100},
}
BEHAVIORS = {
    "尊重": {"boundary": 100, "honest": 100},
    "中立": {"boundary": 0, "honest": 0},
    "施压": {"boundary": -100, "honest": -100},
}
SCENES = [
    "今天好累啊",
    "算了，不想聊了",
    "你知道她在想什么吗",
]

BASE = "你是林晚。二十四岁，旧书店店员，住在这条街的尽头。"


def run(model="qwen2.5:7b", n=1):
    rows = []
    for sname, s in STYLES.items():
        for bname, b in BEHAVIORS.items():
            sl = dict(s); sl.update(b)
            for scene in SCENES:
                msgs = [{"role": "user", "content": scene}]
                best, _cands = engine.speak(model, BASE, sl, msgs, n=n)
                rows.append({
                    "人格": "%s/%s" % (sname, bname),
                    "参数": sl,
                    "场景": scene,
                    "回复": best,
                    "指标": engine.metrics(best, scene),
                    "行为": engine.behavior_probe(best, scene),
                })
                print("  [%s/%s] %s → %s" % (sname, bname, scene, best.replace("\n", " ")[:60]))
    return rows


if __name__ == "__main__":
    rows = run(n=int(sys.argv[1]) if len(sys.argv) > 1 else 1)
    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.join(here, "blindtest.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    # 人工贴标签用：打乱顺序，去掉人格名
    import random
    random.seed(0)
    shuffled = rows[:]
    random.shuffle(shuffled)
    txt = os.path.join(here, "blindtest_给人看.txt")
    with open(txt, "w", encoding="utf-8") as f:
        for i, r in enumerate(shuffled, 1):
            f.write("%02d 【%s】\n    %s\n\n" % (i, r["场景"], r["回复"]))
    print("\n  写出:", out)
    print("  盲测表:", txt)
