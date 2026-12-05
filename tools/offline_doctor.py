# -*- coding: utf-8 -*-
"""离线版自检：确认能在没有网络的情况下跑起来。

检查
  ①  Ollama 在不在（11434）
  ②  要用的本地模型在不在
  ③  陪你的依赖在不在（fastapi / gradio 那套能 import）
  ④  7860 端口空不空

用法
    python tools/offline_doctor.py
    python tools/offline_doctor.py --model xiaogong:0.5b
"""

import argparse
import json
import os
import socket
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ok(msg):
    print("  [OK]   %s" % msg)


def bad(msg, hint=""):
    print("  [!!]   %s" % msg)
    if hint:
        print("         → %s" % hint)


def check_ollama(host="http://127.0.0.1:11434"):
    try:
        with urllib.request.urlopen(host + "/api/version", timeout=4) as r:
            v = json.loads(r.read().decode()).get("version", "?")
        ok("Ollama 在跑（%s）" % v)
        return True
    except Exception:
        bad("Ollama 没在跑", "开始菜单里打开 Ollama，或运行 ollama serve")
        return False


def check_model(name, host="http://127.0.0.1:11434"):
    try:
        with urllib.request.urlopen(host + "/api/tags", timeout=6) as r:
            models = [m.get("name") for m in (json.loads(r.read().decode()).get("models") or [])]
    except Exception:
        bad("读不到模型列表")
        return False
    if name in models:
        ok("模型在：%s" % name)
        return True
    bad("模型不在：%s" % name, "现有：" + "、".join(models[:6]) + "；先 ollama pull 或 ollama create")
    return False


def check_imports():
    need = ["fastapi", "uvicorn", "gradio", "openai", "dotenv"]
    miss = []
    for m in need:
        try:
            __import__(m)
        except Exception:
            miss.append(m)
    if not miss:
        ok("依赖齐（fastapi/uvicorn/gradio/openai/dotenv）")
        return True
    bad("缺依赖：" + "、".join(miss), "pip install " + " ".join(miss))
    return False


def check_port(port=7860):
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", port))
        s.close()
        ok("端口 %d 空闲" % port)
        return True
    except OSError:
        bad("端口 %d 被占用" % port, "先关掉已开的陪你窗口")
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.getenv("PEINI_LOCAL_MODEL", "xiaogong:0.5b"))
    args = ap.parse_args()

    print("离线版自检（%s）\n" % ROOT)
    a = check_ollama()
    b = check_model(args.model) if a else False
    c = check_imports()
    d = check_port(7860)

    print()
    if all([a, b, c, d]):
        print("都能跑。双击「离线版陪你.bat」就行。")
        return 0
    print("上面打 [!!] 的先修掉，再启动。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
