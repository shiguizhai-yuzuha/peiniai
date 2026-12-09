# -*- coding: utf-8 -*-
"""管理员口令（动态日码）

设计目标：
    让“放开预算”这件事需要冷静、需要工具、需要当天的码
    不是防高手，是防“情绪上来随手改”

生成：
    python admin_key.py gen

规则：
    code = HMAC(secret, "日期|机器码")[:10]
    当天有效，跨机器无效，过期作废
"""

import hashlib
import hmac
import os
import platform
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SECRET_FILE = os.path.join(HERE, "admin_secret.txt")


def _secret():
    """优先读 secret 文件；没有就用一份内置盐（开源可读，够用）。"""
    if os.path.exists(SECRET_FILE):
        s = open(SECRET_FILE, encoding="utf-8").read().strip()
        if s:
            return s.encode("utf-8")
    return b"peini-persona-admin-2026-12"


def machine_id():
    raw = (platform.node() or "") + "|" + (platform.machine() or "") + "|" + (os.name or "")
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:8]


def code_for(day=None, machine=None):
    day = day or time.strftime("%Y-%m-%d")
    mid = machine or machine_id()
    body = "%s|%s" % (day, mid)
    return hmac.new(_secret(), body.encode("utf-8"), hashlib.sha256).hexdigest()[:10]


def verify(code, tolerant_days=1):
    """接受今天和前后一天（防跨零点）。"""
    code = (code or "").strip().lower()
    if not code:
        return False, "没有口令"
    now = time.time()
    for d in range(-tolerant_days, tolerant_days + 1):
        day = time.strftime("%Y-%m-%d", time.localtime(now + d * 86400))
        if hmac.compare_digest(code, code_for(day)):
            return True, "ok"
    return False, "口令不对或已过期"


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "gen"
    if cmd == "gen":
        print("  机器码: %s" % machine_id())
        print("  今日口令: %s" % code_for())
        print("  （当天有效，换机器作废）")
    elif cmd == "verify" and len(sys.argv) > 2:
        ok, why = verify(sys.argv[2])
        print("  %s（%s）" % ("通过" if ok else "拒绝", why))
