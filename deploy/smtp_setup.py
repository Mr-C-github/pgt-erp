#!/usr/bin/env python3
"""把真实 SMTP 账号写进 Odoo 的发件服务器。

用法（环境变量提供，不落盘明文到仓库）：
    SMTP_HOST=smtp.example.com SMTP_PORT=587 SMTP_USER=erp@example.com \
    SMTP_PASSWORD='***' SMTP_FROM=erp@example.com SMTP_ENCRYPTION=starttls \
    odoo-venv/bin/python odoo-bin shell -c /Users/carrey/Documents/odoo.conf -d pgt_erp \
      --no-http < deploy/smtp_setup.py

未提供 SMTP_HOST 时只打印当前配置，不做修改。
"""

import os

host = os.environ.get("SMTP_HOST")
port = int(os.environ.get("SMTP_PORT") or 587)
user = os.environ.get("SMTP_USER") or ""
password = os.environ.get("SMTP_PASSWORD") or ""
sender = os.environ.get("SMTP_FROM") or user or "noreply@localhost"
encryption = (os.environ.get("SMTP_ENCRYPTION") or "starttls").lower()

if not host:
    for server in env["ir.mail_server"].search([]):
        print("当前发件服务器: %s:%s (%s)" % (server.smtp_host, server.smtp_port, server.smtp_encryption))
    print("未设置 SMTP_HOST，保持现有配置。")
else:
    server = env["ir.mail_server"].search([("smtp_host", "=", host)], limit=1)
    vals = {
        "name": "生产 SMTP %s" % host,
        "smtp_host": host,
        "smtp_port": port,
        "smtp_user": user or False,
        "smtp_pass": password or False,
        "from_filter": sender,
        "smtp_encryption": encryption,
        "sequence": 1,
    }
    if server:
        server.write(vals)
    else:
        server = env["ir.mail_server"].create(vals)
    # 让新服务器优先于本地收件槽
    env["ir.mail_server"].search([("id", "!=", server.id)]).write({"sequence": 10})
    env.company.write({"email": sender})
    print("发件服务器已更新: %s:%s" % (host, port))
