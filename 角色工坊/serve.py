import http.server, socketserver, os, functools
os.chdir(r"D:\Python学习\演示\角色工坊")
Handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=os.getcwd())
socketserver.TCPServer.allow_reuse_address = True
with socketserver.TCPServer(("127.0.0.1", 8099), Handler) as httpd:
    httpd.serve_forever()
