# -*- coding: utf-8 -*-
"""后台盯屏：每 N 秒抓「多屏协同」→ OCR → 写 data/ocr_live.txt（只读最新一屏）。

用法
    python tools/phone_watch.py --every 8
停止：Ctrl+C，或者删掉 data/ocr_live.flag

只抓屏和识别，不点任何东西、不发任何请求。
"""

import argparse
import io
import os
import sys
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tools import phone_ocr

LIVE = os.path.join(ROOT, "data", "ocr_live.txt")
LOG = os.path.join(ROOT, "data", "ocr_live.log.md")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--every", type=float, default=8.0)
    args = ap.parse_args()

    hwnd, title = phone_ocr.find_window()
    if not hwnd:
        print("找不到「多屏协同」窗口，先连手机。", flush=True)
        return 1
    print("正在盯：%s，每 %.0f 秒一帧" % (title, args.every), flush=True)

    last = None
    n = 0
    while True:
        try:
            img = phone_ocr.grab(hwnd)
            text = phone_ocr.ocr(img)
            if text and text != last:
                last = text
                n += 1
                os.makedirs(os.path.dirname(LIVE), exist_ok=True)
                with io.open(LIVE, "w", encoding="utf-8") as f:
                    f.write("# 最新一屏（%s，第 %d 次变化）\n\n%s\n" % (
                        time.strftime("%H:%M:%S"), n, text))
                with io.open(LOG, "a", encoding="utf-8") as f:
                    f.write("\n## %s\n\n```\n%s\n```\n" % (
                        time.strftime("%Y-%m-%d %H:%M:%S"), text))
                print("[%s] 变了，%d 字" % (time.strftime("%H:%M:%S"), len(text)), flush=True)
        except KeyboardInterrupt:
            return 0
        except Exception as e:
            print("出错：%s" % str(e)[:100], flush=True)
        time.sleep(args.every)


if __name__ == "__main__":
    sys.exit(main())
