# -*- coding: utf-8 -*-
"""本地模型自检：确认 Ollama 能用、模型在、能走陪你这套 OpenAI 兼容调用。

用法
    python tools/check_local_model.py
    python tools/check_local_model.py --model deepseek-r1:8b

它做四件事
    1  查 Ollama 是否在跑（默认 127.0.0.1:11434）
    2  列出已装模型，检查你指定的那个在不在
    3  用 OpenAI SDK 打 /v1/chat/completions，发一句话，量速度
    4  打印启动陪你需要的三行环境变量

不写任何文件、不改任何配置，只打印。
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

DEFAULT_HOST = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")

# Windows 管道里 stdout 默认是 cp936，遇到「←」这类字符会直接抛 UnicodeEncodeError
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def http_json(url, payload=None, timeout=10):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def step(n, text):
    print("\n[%d] %s" % (n, text))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--model", default=os.getenv("PEINI_MODEL", "deepseek-r1:8b"))
    args = ap.parse_args()
    host = args.host.rstrip("/")
    model = args.model
    ok = True

    step(1, "Ollama 在不在：%s" % host)
    try:
        ver = http_json(host + "/api/version", timeout=5)
        print("    OK  version=%s" % ver.get("version", "?"))
    except Exception as e:
        print("    失败：%s" % str(e)[:120])
        print("    先启动：ollama serve（或直接 ollama run %s）" % model)
        return 1

    step(2, "已装模型")
    try:
        tags = http_json(host + "/api/tags", timeout=10).get("models") or []
        names = [m.get("name", "") for m in tags]
        if not names:
            print("    一个都没有，先 ollama pull %s" % model)
            return 1
        for m in tags:
            mark = "  <- 要用这个" if m.get("name") == model else ""
            size = (m.get("size") or 0) / (1024 ** 3)
            print("    %-24s %5.1f GB%s" % (m.get("name", "?"), size, mark))
        if model not in names:
            print("    注意：%s 不在列表里，后面那步大概率失败" % model)
            ok = False
    except Exception as e:
        print("    读模型列表失败：%s" % str(e)[:120])
        ok = False

    step(3, "走 OpenAI 兼容接口发一句话")
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "你叫小暖，说话短，一句就够。"},
            {"role": "user", "content": "说一句你今天记住的事。只回答内容，不要解释思路。"},
        ],
        "temperature": 0.7,
        "max_tokens": 400,
        "stream": False,
    }
    t0 = time.time()
    try:
        r = http_json(host + "/v1/chat/completions", payload, timeout=300)
        dt = time.time() - t0
        msg = ((r.get("choices") or [{}])[0].get("message") or {})
        text = (msg.get("content") or "").strip()
        think = (msg.get("reasoning_content") or "").strip()
        usage = r.get("usage") or {}
        n_out = usage.get("completion_tokens") or 0
        tps = n_out / dt if dt and n_out else 0
        if not text and think:
            print("    回复：(正文为空，推理占了 %d 字)" % len(think))
            print("    原因：R1 先把思考写满，max_tokens 不够就轮不到正文")
            print("    办法：换 deepseek-r1:8b 的 /no_think 前缀，或改用 qwen2.5:7b")
        else:
            print("    回复：%s" % (text[:120] or "(空)"))
        if think:
            print("    思考：%d 字（R1 会先想再说）" % len(think))
        print("    %.1f 秒 · %d token · %.1f tok/s" % (dt, n_out, tps))
        if dt > 20:
            print("    提醒：单句超过 20 秒，当陪伴产品会显得很卡")
    except Exception as e:
        print("    失败：%s" % str(e)[:160])
        ok = False

    step(4, "启动陪你需要的环境变量")
    base = host + "/v1"
    print("    Windows (PowerShell):")
    print('      $env:PEINI_BASE_URL="%s"' % base)
    print('      $env:PEINI_MODEL="%s"' % model)
    print('      $env:PEINI_API_KEY="ollama"')
    print("    Linux / macOS:")
    print('      export PEINI_BASE_URL="%s"' % base)
    print('      export PEINI_MODEL="%s"' % model)
    print('      export PEINI_API_KEY="ollama"')
    print("\n    也可以写进 .env：")
    print("      PEINI_BASE_URL=%s" % base)
    print("      PEINI_MODEL=%s" % model)
    print("      PEINI_API_KEY=ollama")

    print("\n结论：%s" % ("能跑" if ok else "上面有一步没过，先修它"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
