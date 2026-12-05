# -*- coding: utf-8 -*-
"""看训练进度：读 data/status.json，终端刷一行进度条。

用法
    python tools/watch_train.py
    python tools/watch_train.py --once      # 只看一次
"""

import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATUS = os.path.join(ROOT, "data", "status.json")


def bar(pct, width=28):
    fill = int(width * pct)
    return "#" * fill + "-" * (width - fill)


def human(n):
    n = float(n or 0)
    for unit in ["", "K", "M", "G", "T", "P", "E"]:
        if abs(n) < 1000:
            return "%.1f%s" % (n, unit)
        n /= 1000.0
    return "%.1fZ" % n


def fmt_eta(sec):
    sec = int(sec or 0)
    h, m = sec // 3600, (sec % 3600) // 60
    if h:
        return f"{h}h{m:02d}m"
    return f"{m}m{sec % 60:02d}s"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--every", type=float, default=2.0)
    args = ap.parse_args()

    while True:
        try:
            with open(STATUS, encoding="utf-8") as f:
                s = json.load(f)
        except Exception:
            print("等训练开始……（没有 data/status.json）", end="\r", flush=True)
            if args.once:
                return
            time.sleep(args.every)
            continue

        step, total = s.get("step", 0), max(1, s.get("total", 1))
        pct = 100.0 * step / total
        loss = s.get("loss", 0)
        sps = s.get("step_per_sec", 0)
        eta = s.get("eta_sec", 0)
        fd = s.get("flops_done", 0) or 0
        ft = s.get("flops_total", 0) or 0

        # 大格子：100 格，每格 total/100 步
        per = max(1, total // 100)
        macro_filled = min(100, step // per)
        macro = ["".join("##" if r * 10 + c < macro_filled else ".." for c in range(10))
                 for r in range(10)]

        # 小格子：100 格，每步一格，满 100 清零
        micro_filled = step % 100
        micro = ["".join("██" if r * 10 + c < micro_filled else "░░" for c in range(10))
                 for r in range(10)]

        out = ["\033[H\033[J"]
        out.append(" %s   陪你训练" % time.strftime("%H:%M:%S"))
        out.append(" %5d/%d  %.1f%%   loss %.2f   %.2f 步/秒   剩 %s" % (
            step, total, pct, loss, sps, fmt_eta(eta)))
        out.append(" 已算 %s FLOPs" % human(fd))
        out.append("")
        out.append(" 总: 每满 %d 步一格" % per)
        for r in range(10):
            out.append("  " + macro[r])
        out.append(" 当前 100 步: 一步一格")
        for r in range(10):
            out.append("  " + micro[r])
        sys.stdout.write("\n".join(out) + "\n")
        sys.stdout.flush()
        if args.once:
            print()
            return
        time.sleep(args.every)


if __name__ == "__main__":
    main()
