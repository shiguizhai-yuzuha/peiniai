# -*- coding: utf-8 -*-
"""本地代码审查：把 prompt 发给 Ollama 的 deepseek-r1:8b，只报错，不谈风格。

用法
    python code_review.py 文件.py
    python code_review.py 文件.py --model deepseek-r1:8b
    echo "代码" | python code_review.py -        # 从标准输入读

依赖：只需要 Ollama 在跑（默认 127.0.0.1:11434），不用装任何库。
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

SYSTEM = """你是一个严格的代码审查员。你的任务只有一件事：找出这段代码里真实的错误。

规则：
1. 只报你能指出具体位置的问题（文件、行号或函数名）。找不到位置，就不报。
2. 每条必须给四行：
   位置：第几行 / 哪个函数
   问题：一句话说清错在哪
   后果：运行时会怎么坏，或者什么情况下才坏
   改法：给出最小修改后的代码片段（只改这几行，不要重写整个文件）
3. 分三级，不要混：
   【会崩】一定报错或崩溃
   【会错】不崩，但结果不对
   【可疑】依赖上下文才能判断，说明依赖什么
4. 不许说"建议优化""可以更优雅""注意代码风格"。这个任务不管风格。
5. 不许猜 API 行为。不确定某函数返回什么，就写"需要确认 X 的返回值"，不要编。
6. 如果这段代码没有错，就直接说"没找到错误"，并列出你检查过的点（最多三条）。
7. 不要复述代码，不要解释这段代码在做什么。

输出顺序：先列【会崩】，再【会错】，最后【可疑】。每级最多五条，多了说明我在乱贴。"""


def chat(prompt, model, host, timeout=300):
    url = host.rstrip("/") + "/api/chat"
    body = json.dumps({
        "model": model,
        "stream": False,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": prompt},
        ],
        "options": {"temperature": 0.2, "num_ctx": 8192},
    }).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
        return (data.get("message") or {}).get("content", "").strip()
    except urllib.error.URLError as e:
        raise SystemExit("连不上 Ollama（%s）：%s\n先跑 ollama serve 或 ollama run %s" % (host, e, model))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path", help="要审查的文件；- 表示从标准输入读")
    ap.add_argument("--model", default="deepseek-r1:8b")
    ap.add_argument("--host", default=os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434"))
    ap.add_argument("--error", default="", help="把运行时报错一起贴进来，能少猜一半")
    args = ap.parse_args()

    if args.path == "-":
        code = sys.stdin.read()
        name = "<stdin>"
    else:
        if not os.path.exists(args.path):
            raise SystemExit("文件不存在：%s" % args.path)
        with open(args.path, encoding="utf-8", errors="ignore") as f:
            code = f.read()
        name = args.path

    if not code.strip():
        raise SystemExit("没有代码可审")

    prompt = "文件名：%s\n\n```\n%s\n```" % (name, code)
    if args.error.strip():
        prompt += "\n\n运行时出现的报错：\n```\n%s\n```" % args.error.strip()

    print("审查 %s（%d 字符）→ %s\n" % (name, len(code), args.model))
    print(chat(prompt, args.model, args.host))


if __name__ == "__main__":
    main()
