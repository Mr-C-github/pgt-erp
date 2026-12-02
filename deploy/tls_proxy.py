#!/usr/bin/env python3
"""标准库 TLS 反向代理：把 https://127.0.0.1:8443 转发到 Odoo 的 8069。

本机没有 nginx / caddy 时用它给 Odoo 加 HTTPS 终止，避免为开发环境装一整套 web 服务器。
生产环境请换成 nginx / caddy 并配正式证书与 HSTS。

用法：
    python3 deploy/tls_proxy.py --cert deploy/certs/odoo.crt --key deploy/certs/odoo.key
"""

import argparse
import http.client
import ssl
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM_HOST = "127.0.0.1"
UPSTREAM_PORT = 8069
HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade",
}


class ProxyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _proxy(self):
        parsed = urllib.parse.urlsplit(self.path)
        target = parsed.path + (("?" + parsed.query) if parsed.query else "")
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None

        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_BY_HOP}
        headers["X-Forwarded-Proto"] = "https"
        headers["X-Forwarded-For"] = self.client_address[0]
        headers["Host"] = "%s:%s" % (UPSTREAM_HOST, UPSTREAM_PORT)

        conn = http.client.HTTPConnection(UPSTREAM_HOST, UPSTREAM_PORT, timeout=600)
        try:
            conn.request(self.command, target or "/", body=body, headers=headers)
            resp = conn.getresponse()
            payload = resp.read()
        except OSError as exc:
            self.send_error(502, "upstream unreachable: %s" % exc)
            return
        finally:
            conn.close()

        self.send_response(resp.status)
        for key, value in resp.getheaders():
            if key.lower() not in HOP_BY_HOP and key.lower() != "content-length":
                self.send_header(key, value)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _proxy

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cert", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--port", type=int, default=8443)
    args = parser.parse_args()

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(args.cert, args.key)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), ProxyHandler)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    print("https://127.0.0.1:%s -> http://%s:%s" % (args.port, UPSTREAM_HOST, UPSTREAM_PORT), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
