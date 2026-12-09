# -*- coding: utf-8 -*-
"""角色工坊 · 本地服务

  静态页 + 一个 /api/chat，转发到本机 Ollama。
  纯本地，不连外网，不碰服务器。
"""

import json
import os
import urllib.request
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine
import integrity
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
OLLAMA = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen2.5:7b"
MEM_FILE = os.path.join(ROOT, "memory.json")


def mem_load():
    try:
        with open(MEM_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def mem_save(d):
    try:
        with open(MEM_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def ollama_chat(model, system, messages, temperature=0.8):
    payload = {
        "model": model or DEFAULT_MODEL,
        "stream": False,
        "options": {"temperature": float(temperature), "num_predict": 300},
        "messages": ([{"role": "system", "content": system}] if system else []) + messages,
    }
    req = urllib.request.Request(
        OLLAMA + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=180) as r:
        d = json.loads(r.read().decode("utf-8"))
    return (d.get("message") or {}).get("content", ""), d.get("eval_count", 0)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def log_message(self, fmt, *args):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/memory"):
            sid = (self.path.split("sid=")[-1] if "sid=" in self.path else "web")
            store = mem_load()
            return self._json({"ok": True, "facts": store.get(sid, [])})

        if self.path.startswith("/api/policy"):
            try:
                import policy
                return self._json({"ok": True, **policy.snapshot()})
            except Exception as e:
                return self._json({"ok": False, "error": str(e)[:120]})

        if self.path.startswith("/api/models"):
            try:
                with urllib.request.urlopen(OLLAMA + "/api/tags", timeout=10) as r:
                    d = json.loads(r.read().decode("utf-8"))
                names = [m["name"] for m in d.get("models", [])]
                return self._json({"ok": True, "models": names})
            except Exception as e:
                return self._json({"ok": False, "error": str(e)[:120], "models": []})
        return super().do_GET()

    def do_POST(self):
        if self.path != "/api/chat":
            return self._json({"ok": False, "error": "not found"}, 404)
        n = int(self.headers.get("Content-Length") or 0)
        try:
            req = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except Exception:
            return self._json({"ok": False, "error": "bad json"}, 400)
        try:
            sliders = req.get("sliders") or {}
            sid = req.get("session_id") or "web"
            # 记忆：抽事实、存、注入
            store = mem_load()
            mem = store.setdefault(sid, [])
            last_user = ""
            for m in reversed(req.get("messages") or []):
                if m.get("role") == "user":
                    last_user = m.get("content") or ""
                    break
            for f in engine.memory_extract(last_user):
                if f not in mem:
                    mem.append(f)
            store[sid] = mem[-20:]
            mem_save(store)
            system = (req.get("system") or "") + "\n\n" + engine.memory_block(mem)

            best, cands = engine.speak(
                req.get("model") or DEFAULT_MODEL,
                system, sliders, req.get("messages") or [], n=3,
                session_id=req.get("session_id") or "web",
                heavy_enabled=bool(req.get("heavy_enabled")),
                unlock_code=req.get("unlock_code"),
            )
            return self._json({"ok": True, "text": best, "cands": cands,
                               "metrics": engine.metrics(best)})
        except Exception as e:
            return self._json({"ok": False, "error": str(e)[:200]}, 502)


BANNER = """
  ────────────────────────────────────────────
   角色工坊 · 本地原型
   负分总额上限 500（需要授权才能放开）
   这个限制是为了保护使用者，不是为了防你
   禁止用于精神控制、诈骗、PUA 培训
  ────────────────────────────────────────────
"""


if __name__ == "__main__":
    integrity.check()
    print(BANNER, flush=True)
    srv = ThreadingHTTPServer(("127.0.0.1", 8099), Handler)
    print("  角色工坊: http://127.0.0.1:8099", flush=True)
    srv.serve_forever()
