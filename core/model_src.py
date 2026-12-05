# -*- coding: utf-8 -*-
"""模型来源：云端 API / 本地部署（Ollama）。

和 mode.py 一个路子：
- 按用户存一行，不按角色（模型是算力选择，不是关系）
- 默认 cloud，没记录就是 cloud
- 切换本身是"发生过的选择"，调用方可以写一条里程碑

用法
    from core import model_src
    src = model_src.get_source(user_id)        # "cloud" | "local"
    model_src.set_source(user_id, "local")
"""

from __future__ import annotations

import os
import sqlite3
import threading

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "love_bot.db")

SOURCES = ("cloud", "local", "codex")
# 允许带具体模型名：local:<ollama 里的模型名>，例如 local:qwen2.5:3b
DEFAULT_SOURCE = os.getenv("PEINI_MODEL_SOURCE", "cloud").strip().lower()
if DEFAULT_SOURCE not in SOURCES:
    DEFAULT_SOURCE = "cloud"

_lock = threading.Lock()
_cache: dict[str, str] = {}
_ready = False


def normalize(src: str | None) -> str:
    """cloud / local / local:<模型名>，其它一律回默认。"""
    raw = (src or "").strip()
    low = raw.lower()
    if low == "cloud":
        return "cloud"
    if low == "codex":
        return "codex"
    if low == "local":
        return "local"
    if low.startswith("local:"):
        name = raw.split(":", 1)[1].strip()
        return ("local:" + name) if name else "local"
    return DEFAULT_SOURCE


def _ensure_table(conn) -> None:
    global _ready
    if _ready:
        return
    conn.execute(
        "CREATE TABLE IF NOT EXISTS user_model_source ("
        " user_id TEXT PRIMARY KEY,"
        " source TEXT NOT NULL,"
        " updated_at TEXT DEFAULT CURRENT_TIMESTAMP)"
    )
    conn.commit()
    _ready = True


def _conn():
    conn = sqlite3.connect(DB_PATH, timeout=5)
    _ensure_table(conn)
    return conn


def get_source(user_id: str) -> str:
    key = user_id or ""
    if key in _cache:
        return _cache[key]
    src = ""
    try:
        with _lock:
            conn = _conn()
            try:
                row = conn.execute(
                    "select source from user_model_source where user_id=?", (key,)
                ).fetchone()
            finally:
                conn.close()
        if row and row[0]:
            got = row[0].strip()
            if got in SOURCES or got.startswith("local:"):
                src = got
    except Exception as e:
        print(f"[模型来源] 读取失败，按默认：{e}", flush=True)
    src = src or DEFAULT_SOURCE
    _cache[key] = src
    return src


def set_source(user_id: str, src: str) -> str:
    s = normalize(src)
    try:
        with _lock:
            conn = _conn()
            try:
                conn.execute(
                    "insert into user_model_source(user_id, source, updated_at) "
                    "values(?,?,CURRENT_TIMESTAMP) "
                    "on conflict(user_id) do update set source=excluded.source, "
                    "updated_at=CURRENT_TIMESTAMP",
                    (user_id or "", s),
                )
                conn.commit()
            finally:
                conn.close()
        _cache[user_id or ""] = s
    except Exception as e:
        print(f"[模型来源] 写入失败：{e}", flush=True)
    return s


def clear_cache() -> None:
    _cache.clear()
