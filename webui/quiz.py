# -*- coding: utf-8 -*-
"""刷题站：挂在 /quiz/ 下，复用陪你同一个进程。

数据：
  quiz/quiz_bank.json   题库（chapters 结构）
  quiz/progress.db      答题记录
"""

import json
import os
import sqlite3

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DIR = os.path.join(_ROOT, "quiz")
_DB = os.path.join(_DIR, "progress.db")

router = APIRouter()


def _bank():
    with open(os.path.join(_DIR, "quiz_bank.json"), encoding="utf-8") as f:
        return json.load(f)


def _db():
    conn = sqlite3.connect(_DB)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS answers("
        " id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " qid INTEGER, pick TEXT, right INTEGER, ts TEXT DEFAULT CURRENT_TIMESTAMP)"
    )
    return conn


@router.get("/quiz")
def _quiz_root():
    return RedirectResponse("/quiz/")


@router.get("/quiz/", response_class=HTMLResponse)
def _quiz_index():
    with open(os.path.join(_DIR, "index.html"), encoding="utf-8") as f:
        return HTMLResponse(f.read())


@router.get("/quiz/api/bank")
def _quiz_bank():
    return _bank()


@router.get("/quiz/api/stats")
def _quiz_stats():
    try:
        conn = _db()
        total, right = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(right),0) FROM answers").fetchone()
        rows = conn.execute("SELECT qid, right FROM answers").fetchall()
        conn.close()
        wrong, counter = [], {}
        for qid, ok in rows:
            if not ok:
                counter[qid] = counter.get(qid, 0) + 1
        wrong = [q for q, c in counter.items() if c >= 0]
        return {"total": total, "right": right,
                "rate": round(right * 100.0 / total, 1) if total else 0.0,
                "wrong_qids": wrong, "wrong_count": counter}
    except Exception as e:
        return {"total": 0, "right": 0, "rate": 0.0, "wrong_qids": [], "error": str(e)}


@router.post("/quiz/api/answer")
async def _quiz_answer(request: Request):
    try:
        d = await request.json()
    except Exception:
        d = {}
    qid = int(d.get("qid") or 0)
    pick = str(d.get("pick") or "")
    ok = 0
    for ch in _bank().get("chapters", []):
        for it in ch.get("items", []):
            if it.get("id") == qid:
                ok = 1 if str(it.get("ans")) == pick else 0
                break
    conn = _db()
    conn.execute("INSERT INTO answers(qid, pick, right) VALUES(?,?,?)", (qid, pick, ok))
    conn.commit()
    conn.close()
    return {"ok": True, "right": ok == 1}


@router.post("/quiz/api/reset")
def _quiz_reset():
    conn = _db()
    conn.execute("DELETE FROM answers")
    conn.commit()
    conn.close()
    return {"ok": True}


def register(app):
    app.include_router(router)
