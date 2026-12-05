# -*- coding: utf-8 -*-
"""SSH 隧道：本地 6006 → 云端 6006，让"自定义服务"打不开时也能看可视化。

用法
    python tunnel_6006.py
然后浏览器打开 http://127.0.0.1:6006/live
"""

import select
import socket
import socketserver
import threading

import paramiko

SSH_HOST = "region-9.autodl.pro"
SSH_PORT = 46748
SSH_USER = "root"
SSH_PWD = "Zm1Yug+.rP-tzs%z5yDD%:w6Hf6fF/ny"
REMOTE_HOST = "127.0.0.1"
REMOTE_PORT = 6006
LOCAL_PORT = 6006


class Forward(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            chan = self.ssh_transport.open_channel(
                "direct-tcpip",
                (REMOTE_HOST, REMOTE_PORT),
                self.request.getpeername(),
            )
        except Exception as e:
            print("[隧道] 打开通道失败：%s" % e, flush=True)
            return
        if chan is None:
            print("[隧道] 通道为空", flush=True)
            return
        try:
            while True:
                r, _, _ = select.select([self.request, chan], [], [], 1)
                if self.request in r:
                    data = self.request.recv(4096)
                    if not data:
                        break
                    chan.send(data)
                if chan in r:
                    data = chan.recv(4096)
                    if not data:
                        break
                    self.request.send(data)
        except Exception:
            pass
        finally:
            chan.close()
            self.request.close()


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    t = paramiko.Transport((SSH_HOST, SSH_PORT))
    t.connect(username=SSH_USER, password=SSH_PWD)
    print("[隧道] SSH 已连上", flush=True)
    Forward.ssh_transport = t

    srv = Server(("127.0.0.1", LOCAL_PORT), Forward)
    print("[隧道] 本地 http://127.0.0.1:%d/live  →  %s:%d/db" % (LOCAL_PORT, SSH_HOST, REMOTE_PORT), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
