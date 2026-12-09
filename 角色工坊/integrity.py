# -*- coding: utf-8 -*-
"""完整性校验

用法：
    python integrity.py build     生成/更新 manifest.json
    python integrity.py check     校验（server.py 启动时会自动调用）

设计：
    manifest 里记录每个文件的 sha256 和总签名（HMAC）
    启动时逐个比对；缺文件、改文件、改清单 → 直接退出

注意：
    这挡得住误改、误删、随手改代码
    挡不住“把这段校验代码删掉”的人——那是另一层的事
"""

import hashlib
import hmac
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(HERE, "manifest.json")

# 参与校验的文件（代码 + 数据，不含运行时产物）
WATCH = [
    "engine.py", "examples.json", "policy.py", "server.py",
    "index.html", "blindtest.py", "admin_key.py", "integrity.py",
]
# 运行时产物 / 可变文件，不校验
IGNORE = {"manifest.json", "memory.json", "policy_log.jsonl",
          "blindtest.json", "blindtest_给人看.txt"}

_SECRET = b"peini-persona-2026-12-local-integrity"


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _sign(files):
    body = json.dumps(files, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hmac.new(_SECRET, body, hashlib.sha256).hexdigest()


def build():
    files = {}
    for name in WATCH:
        p = os.path.join(HERE, name)
        if os.path.exists(p):
            files[name] = _sha(p)
    data = {"files": files, "sig": _sign(files), "version": 1}
    with open(MANIFEST, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print("  已生成 manifest.json，%d 个文件" % len(files))
    return data


def check(verbose=True):
    if not os.path.exists(MANIFEST):
        if verbose:
            print("  [完整性] 没有 manifest.json，跳过校验")
        return True
    try:
        with open(MANIFEST, encoding="utf-8") as f:
            data = json.load(f)
        files = data.get("files") or {}
        if data.get("sig") != _sign(files):
            print("  [完整性] 清单被改动过，拒绝启动")
            sys.exit(2)
    except SystemExit:
        raise
    except Exception as e:
        print("  [完整性] 清单读不了：%s" % e)
        sys.exit(2)

    bad = []
    for name, want in files.items():
        p = os.path.join(HERE, name)
        if not os.path.exists(p):
            bad.append((name, "缺失"))
            continue
        got = _sha(p)
        if got != want:
            bad.append((name, "被改"))
    if bad:
        print("  [完整性] 以下文件不一致，拒绝启动：")
        for name, why in bad:
            print("     - %s：%s" % (name, why))
        sys.exit(2)
    if verbose:
        print("  [完整性] 通过（%d 个文件）" % len(files))
    return True


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "build":
        build()
    else:
        check()
