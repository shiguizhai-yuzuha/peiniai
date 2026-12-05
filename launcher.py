# -*- coding: utf-8 -*-
"""陪你 · 本地版启动器

流程
    ① 确认 Ollama 在跑（不在就拉起来）
    ② 起启动页（声明 → 同意 → 预热测速 → 推荐）
    ③ 用户点「进入」后，起主程序，浏览器跳到主界面

全程只连 127.0.0.1，不访问外网。
"""

import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
# 打包后资源在 _internal（sys._MEIPASS），开发时就在项目根
BASE = getattr(sys, "_MEIPASS", ROOT)
sys.path.insert(0, ROOT)

BOOT_PORT = 7859
MAIN_PORT = 7860


def port_open(port, host="127.0.0.1"):
    with socket.socket() as s:
        s.settimeout(0.4)
        return s.connect_ex((host, port)) == 0


def _user_env(name):
    """从用户环境变量里读（进程启动得早时可能没继承）。"""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            v, _ = winreg.QueryValueEx(k, name)
            return v
    except Exception:
        return None


def ensure_ollama():
    """Ollama 没起就尝试拉起来。"""
    # 模型目录必须指对，否则会起一个“空库”的服务
    if not os.environ.get("OLLAMA_MODELS"):
        _m = _user_env("OLLAMA_MODELS")
        if _m:
            os.environ["OLLAMA_MODELS"] = _m
            print("[启动] OLLAMA_MODELS = %s" % _m, flush=True)

    if port_open(11434):
        print("[启动] Ollama 已在运行", flush=True)
        return True
    candidates = [
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe"),
        r"C:\Program Files\Ollama\ollama.exe",
        r"C:\Program Files\Ollama\ollama app.exe",
    ]
    for exe in candidates:
        if os.path.exists(exe):
            try:
                subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, env=os.environ.copy(),
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                print("[启动] 已拉起 Ollama：%s" % exe, flush=True)
            except Exception as e:
                print("[启动] 拉起 Ollama 失败：%s" % e, flush=True)
                return False
            for _ in range(30):
                if port_open(11434):
                    return True
                time.sleep(0.5)
    print("[启动] 找不到 Ollama，启动页会提示你去装", flush=True)
    return False


def start_boot_server():
    from tools import boot_page
    import threading as _t
    srv = boot_page.make_server(BOOT_PORT)
    _t.Thread(target=srv.serve_forever, daemon=True).start()
    print("[启动] 启动页 http://127.0.0.1:%d" % BOOT_PORT, flush=True)
    return srv


def wait_agree(timeout=1800):
    from tools import boot_page
    t0 = time.time()
    while time.time() - t0 < timeout:
        if os.path.exists(boot_page.AGREE_FLAG):
            return True
        time.sleep(0.5)
    return False


def start_main_app():
    print("[启动] 加载主程序……", flush=True)
    import app as main_app
    demo = main_app.demo
    threading.Thread(
        target=lambda: demo.queue(default_concurrency_limit=None).launch(
            server_name="127.0.0.1", server_port=MAIN_PORT,
            allowed_paths=[os.path.join(BASE, "static")],
            show_error=True, quiet=True,
        ),
        daemon=True,
    ).start()


def main():
    # 让所有相对路径（static/app/index.html 等）都能找到
    os.chdir(BASE)
    os.environ.setdefault("PEINI_DB", os.path.join(BASE, "love_bot.db"))
    # 本地版：强制走本机 Ollama，不要用 .env 里的云端 key
    os.environ["PEINI_BASE_URL"] = "http://127.0.0.1:11434/v1"
    os.environ["PEINI_API_KEY"] = "ollama"
    os.environ.setdefault("PEINI_MODEL", "xiaogong:7b-q4")
    print("=" * 46, flush=True)
    print("  陪你 · 本地版", flush=True)
    print("  全程不联网，数据只在这台电脑上", flush=True)
    print("=" * 46, flush=True)

    ensure_ollama()

    from tools import boot_page
    already = os.path.exists(boot_page.AGREE_FLAG)

    if already and port_open(BOOT_PORT if "BOOT_PORT" in globals() else 7859):
        pass  # 另一实例已在跑

    if already:
        # 同意过了：直接起主界面并开它
        if not port_open(MAIN_PORT):
            start_main_app()
            for _ in range(120):
                if port_open(MAIN_PORT):
                    break
                time.sleep(0.5)
        webbrowser.open("http://127.0.0.1:%d/" % MAIN_PORT)
        print("[启动] 已按上次的同意直接进入", flush=True)
        while True:
            time.sleep(3600)

    start_boot_server()
    webbrowser.open("http://127.0.0.1:%d/" % BOOT_PORT)

    if not wait_agree():
        print("[退出] 没等到同意，直接关了", flush=True)
        return

    # 主界面可能已经开着
    if not port_open(MAIN_PORT):
        start_main_app()
        for _ in range(60):
            if port_open(MAIN_PORT):
                break
            time.sleep(0.5)

    print("[启动] 主界面 http://127.0.0.1:%d" % MAIN_PORT, flush=True)
    print("[提示] 关掉这个窗口即停止服务", flush=True)

    # 保活
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
