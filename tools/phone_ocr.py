# -*- coding: utf-8 -*-
"""抓「多屏协同」窗口 → 本地 OCR → 输出文字。

用法
    python tools/phone_ocr.py            # 回车抓一帧
    python tools/phone_ocr.py --loop     # 一直抓（回车触发）
    python tools/phone_ocr.py --save     # 同时追加到 data/ocr_log.md

全程本地：截图在本机，OCR 在本机（RapidOCR），不联网。
"""

import argparse
import ctypes
import ctypes.wintypes as wt
import io
import os
import sys
import time

from PIL import ImageGrab

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_MD = os.path.join(ROOT, "data", "ocr_log.md")

user32 = ctypes.windll.user32


def find_window(keywords=("多屏协同", "HwMirror")):
    """按标题或进程名找窗口，返回 (hwnd, title)。"""
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n <= 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        title = buf.value
        if any(k in title for k in keywords):
            found.append((hwnd, title))
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else (None, "")


def window_rect(hwnd):
    rect = wt.RECT()
    # DwmGetWindowAttribute(9 = DWMWA_EXTENDED_FRAME_BOUNDS) 更准
    try:
        ctypes.windll.dwmapi.DwmGetWindowAttribute(
            hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect))
    except Exception:
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def bring_to_front(hwnd):
    user32.ShowWindow(hwnd, 9)          # SW_RESTORE
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.25)


def grab(hwnd):
    bring_to_front(hwnd)
    l, t, r, b = window_rect(hwnd)
    if r - l < 50 or b - t < 50:
        raise RuntimeError("窗口太小或者被最小化了")
    return ImageGrab.grab(bbox=(l, t, r, b), all_screens=True)


_ocr = None


def ocr(img):
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR()
    import numpy as np
    res, _ = _ocr(np.array(img.convert("RGB")))
    if not res:
        return ""
    lines = []
    for box, text, score in res:
        if float(score) < 0.5:
            continue
        y = sum(p[1] for p in box) / 4.0
        x = min(p[0] for p in box)
        lines.append((y, x, text))
    lines.sort()
    # 同一行的拼起来
    out, cur_y, cur = [], None, []
    for y, x, text in lines:
        if cur_y is None or abs(y - cur_y) <= 12:
            cur.append(text)
            cur_y = y if cur_y is None else cur_y
        else:
            out.append("".join(cur))
            cur, cur_y = [text], y
    if cur:
        out.append("".join(cur))
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--loop", action="store_true", help="回车抓，q 退出")
    ap.add_argument("--save", action="store_true", help="追加到 data/ocr_log.md")
    ap.add_argument("--title", default="多屏协同", help="窗口标题关键字")
    args = ap.parse_args()

    hwnd, title = find_window((args.title, "HwMirror"))
    if not hwnd:
        print("找不到窗口：先打开「多屏协同」再运行。")
        return 1

    print("窗口：%s" % title)
    while True:
        if args.loop:
            cmd = input("\n回车抓一帧，q 退出 > ").strip().lower()
            if cmd == "q":
                return 0
        t0 = time.time()
        img = grab(hwnd)
        text = ocr(img)
        dt = time.time() - t0
        print("\n--- OCR（%.1fs，%d 字）---" % (dt, len(text)))
        print(text or "（没认出字）")
        try:
            import pyperclip
            pyperclip.copy(text)
            print("\n（已复制到剪贴板）")
        except Exception:
            pass
        if args.save and text:
            os.makedirs(os.path.dirname(OUT_MD), exist_ok=True)
            with io.open(OUT_MD, "a", encoding="utf-8") as f:
                f.write("\n\n## %s\n\n```\n%s\n```\n" % (
                    time.strftime("%Y-%m-%d %H:%M:%S"), text))
            print("（已追加到 %s）" % OUT_MD)
        if not args.loop:
            return 0


if __name__ == "__main__":
    sys.exit(main())
