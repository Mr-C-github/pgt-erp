#!/usr/bin/env python3
"""把真实 SMTP 账号写进 Odoo 的发件服务器，并在切换前先验通。

凭据来源（优先级从高到低，都不入库）：
    1. 环境变量 SMTP_HOST / SMTP_PORT / SMTP_USER / SMTP_PASSWORD / SMTP_FROM
       / SMTP_ENCRYPTION / SMTP_AUTH
    2. 凭据文件（默认 ~/.pgt-erp-secrets/mail.env，可用 SMTP_ENV_FILE 覆盖）
       格式就是 KEY=VALUE 每行一条，别提交进仓库

行为：
    没给 SMTP_HOST      → 只打印当前发件服务器与待填的凭据文件路径，不改任何东西
    给了 SMTP_HOST      → 先建/改记录，再调 ir.mail_server.test_smtp_connection()
                           （它只走 MAIL FROM / RCPT TO / DATA 握手，不真的发信）
                         验通才启用并把本地收件槽归档；验不通则回滚并保留旧配置

为什么要「先验再切」：
    直接写库会让生产流量立刻指向一个连不上的服务器，门户通知、邀请、单据邮件
    全部静默失败；而 Odoo 的发信失败只写日志，业务界面上看不出来。

跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/smtp_setup.py
    # 换服务商时：SMTP_HOST=smtp.example.com ... 同上加前缀
"""

import os

SECRETS = os.path.expanduser(os.environ.get("SMTP_ENV_FILE") or "~/.pgt-erp-secrets/mail.env")
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def load_secrets(path):
    values = {}
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                values[key.strip()] = val.strip().strip("\"'")
    except FileNotFoundError:
        pass
    return values


def masked(value):
    if not value:
        return "（空）"
    return value[:2] + "*" * max(1, len(value) - 4) + value[-2:] if len(value) > 4 else "***"


secrets = load_secrets(SECRETS)


def cfg(name, default=""):
    return os.environ.get(name) or secrets.get(name) or default


host = cfg("SMTP_HOST")
Mail = env["ir.mail_server"]
current = Mail.search([("active", "=", True)], order="sequence, id", limit=1)

if not host:
    print("当前生效发件服务器: %s" % (
        "%s:%s (%s)" % (current.smtp_host, current.smtp_port, current.smtp_encryption) if current else "无"))
    print("待填凭据文件: %s" % SECRETS)
    print("填好后重跑本脚本；字段：SMTP_HOST/SMTP_PORT/SMTP_USER/SMTP_PASSWORD/SMTP_FROM/SMTP_ENCRYPTION")
    print("未设置 SMTP_HOST，未做任何修改。")
    raise SystemExit(0)

port = int(cfg("SMTP_PORT") or 587)
user = cfg("SMTP_USER")
password = cfg("SMTP_PASSWORD")
sender = cfg("SMTP_FROM") or user
encryption = cfg("SMTP_ENCRYPTION") or ("ssl_strict" if port == 465 else "starttls_strict")
auth = cfg("SMTP_AUTH") or "login"

if not sender or "@" not in sender:
    print("中止：SMTP_FROM 必须是完整邮箱（当前 %r）" % sender)
    raise SystemExit(2)
if host in LOCAL_HOSTS and os.environ.get("SMTP_ALLOW_LOCAL") != "1":
    print("中止：%s 是本地收件槽，生产请填真实服务商地址" % host)
    print("（仅调试/预发可加 SMTP_ALLOW_LOCAL=1 放行）")
    raise SystemExit(2)

vals = {
    "name": "生产 SMTP %s" % host,
    "smtp_host": host,
    "smtp_port": port,
    "smtp_user": user or False,
    "smtp_pass": password or False,
    "smtp_authentication": auth,
    "smtp_encryption": encryption,
    "from_filter": sender,
    "sequence": 1,
    "active": True,
}

# 用 (host, port) 认记录，避免换端口时留下两条打架的服务器
server = Mail.search([("smtp_host", "=", host)], limit=1)
snapshot = None
if server:
    snapshot = {k: server[k] for k in vals}
    server.write(vals)
    print("更新发件服务器 %s:%s（%s / %s）" % (host, port, encryption, auth))
else:
    server = Mail.create(vals)
    print("新建发件服务器 %s:%s（%s / %s）" % (host, port, encryption, auth))
print("凭据: user=%s pass=%s" % (user or "（无）", masked(password)))

# 先验：握手 + MAIL FROM + RCPT TO + DATA，不真的投递
try:
    server.test_smtp_connection()
except Exception as exc:  # noqa: BLE001
    env.cr.rollback()
    print("验收失败，已回滚，旧配置保持不动：")
    print("  %s" % str(exc).splitlines()[0][:200])
    print("排查顺序：端口/加密方式是否匹配（465 用 ssl_*，587 用 starttls_*）、")
    print("          SMTP_USER 是否需填完整邮箱、服务商是否要单独开 SMTP、是否要应用专用密码")
    raise SystemExit(3)

# 验通才切流量：归档本地收件槽，其余服务器降优先级
Mail.search([("id", "!=", server.id), ("smtp_host", "in", list(LOCAL_HOSTS))]).write(
    {"active": False, "sequence": 99})
Mail.search([("id", "!=", server.id), ("active", "=", True)]).write({"sequence": 50})
env.company.write({"email": sender})
env["ir.config_parameter"].sudo().set_param("mail.default.from", sender)
env.cr.commit()

print("已切换：本地收件槽归档，%s 优先（sequence=1）" % host)
print("默认发件人: %s" % sender)
to = cfg("SMTP_TEST_TO")
if to:
    mail = env["mail.mail"].create({
        "subject": "PGT ERP 发件通道测试",
        "body_html": "<p>这封信由 deploy/smtp_setup.py 发出，收到即表示发件通道可用。</p>",
        "email_from": sender,
        "email_to": to,
    })
    mail.send(raise_exception=False)
    env.cr.commit()
    print("测试信 → %s：state=%s%s" % (
        to, mail.state,
        ("，失败原因：%s" % mail.failure_reason.splitlines()[0][:120]) if mail.failure_reason else ""))
else:
    print("下一步：设 SMTP_TEST_TO=收件邮箱 重跑，可发一封真实测试信验证投递")
