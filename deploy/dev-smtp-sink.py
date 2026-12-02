#!/usr/bin/env python3
"""开发用 SMTP 收件槽：只收不发，把每封邮件落到 MAILBOX_DIR。

用途：本地验证邀请、门户通知、单据确认邮件能否真正发出，
不依赖外网、不需要账号密码，也不需要额外依赖（纯标准库）。
"""

import os
import pathlib
import socketserver
import time

MAILBOX = pathlib.Path(os.environ.get("MAILBOX_DIR", "/Users/carrey/Documents/odoo-data/mailbox"))
HOST = os.environ.get("SMTP_SINK_HOST", "127.0.0.1")
PORT = int(os.environ.get("SMTP_SINK_PORT", "1025"))


class SmtpSink(socketserver.StreamRequestHandler):
    timeout = 60

    def reply(self, line):
        self.wfile.write((line + "\r\n").encode())
        self.wfile.flush()

    def handle(self):
        self.reply("220 pgt-erp dev sink")
        collecting = False
        body = []
        while True:
            raw = self.rfile.readline()
            if not raw:
                return
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if collecting:
                if line == ".":
                    collecting = False
                    self.store(body)
                    body = []
                    self.reply("250 2.0.0 queued")
                else:
                    body.append(line[1:] if line.startswith("..") else line)
                continue
            verb = line.upper()
            if verb.startswith(("EHLO", "HELO")):
                self.wfile.write(b"250-pgt-erp dev sink\r\n250-8BITMIME\r\n250 OK\r\n")
                self.wfile.flush()
            elif verb.startswith(("MAIL FROM", "RCPT TO", "RSET", "NOOP")):
                self.reply("250 2.0.0 OK")
            elif verb.startswith("DATA"):
                collecting = True
                self.reply("354 end with <CRLF>.<CRLF>")
            elif verb.startswith("QUIT"):
                self.reply("221 2.0.0 bye")
                return
            else:
                self.reply("250 2.0.0 OK")

    @staticmethod
    def store(lines):
        MAILBOX.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = MAILBOX / f"{stamp}-{os.getpid()}-{int(time.time() * 1000) % 1000}.eml"
        target.write_text("\n".join(lines), encoding="utf-8")
        print(f"[sink] {target} ({len(lines)} lines)", flush=True)


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    MAILBOX.mkdir(parents=True, exist_ok=True)
    print(f"[sink] listening on {HOST}:{PORT}, mailbox={MAILBOX}", flush=True)
    Server((HOST, PORT), SmtpSink).serve_forever()
