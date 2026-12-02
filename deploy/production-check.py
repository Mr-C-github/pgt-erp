#!/usr/bin/env python3
"""上线前自检：一条命令列出仍依赖外部开通或默认值未改的项。

不读 Odoo 的 ORM，只查库与文件，避免为一次检查拉起服务。
退出码 0 = 无 BLOCKER；1 = 存在 BLOCKER。
"""

import datetime
import os
import socket
import sys

import psycopg2

DB = os.environ.get("DB_NAME", "pgt_erp")
CONF = "/Users/carrey/Documents/odoo.conf"
BACKUP_DIR = "/Users/carrey/Documents/odoo-backups"
DATA_DIR = "/Users/carrey/Documents/odoo-data"

results = []


def add(level, item, detail):
    results.append((level, item, detail))


def main():
    conn = psycopg2.connect(dbname=DB, user="odoo", password="odoo", host="127.0.0.1")
    cur = conn.cursor()

    def one(sql):
        cur.execute(sql)
        row = cur.fetchone()
        return row[0] if row else None

    # 1. 发件服务器指向本地收件槽 = 生产发不出邮件
    host = one("select smtp_host from ir_mail_server order by sequence limit 1")
    if not host:
        add("BLOCKER", "发件服务器", "未配置")
    elif host in ("127.0.0.1", "localhost"):
        add("BLOCKER", "发件服务器", "%s 是本地收件槽，生产需 run deploy/smtp_setup.py" % host)
    else:
        add("PASS", "发件服务器", host)

    # 2. 支付渠道
    enabled = one("select count(*) from payment_provider where state = 'enabled'")
    add("PASS" if enabled else "BLOCKER", "支付渠道", "%s 个已启用" % enabled)

    # 3. 角色账号
    users = one("select count(*) from res_users where active and share = false")
    add("PASS" if users >= 4 else "WARN", "内部账号", "%s 个" % users)

    # 4. 备份新鲜度（26 小时）
    newest = None
    if os.path.isdir(BACKUP_DIR):
        stamps = sorted(
            (d for d in os.listdir(BACKUP_DIR) if d.startswith(DB + "-")),
            reverse=True,
        )
        if stamps:
            newest = os.path.getmtime(os.path.join(BACKUP_DIR, stamps[0]))
    if not newest:
        add("BLOCKER", "备份", "没有备份目录")
    else:
        age_h = (datetime.datetime.now().timestamp() - newest) / 3600.0
        add("PASS" if age_h < 26 else "BLOCKER", "备份", "最近一次 %.1f 小时前" % age_h)

    # 5. 附件目录
    filestore = os.path.join(DATA_DIR, "filestore", DB)
    add("PASS" if os.path.isdir(filestore) else "WARN", "附件目录",
        filestore if os.path.isdir(filestore) else "不存在")

    # 6. HTTPS 终止
    try:
        with socket.create_connection(("127.0.0.1", 8443), timeout=2):
            add("PASS", "HTTPS", "8443 可连接（自签证书，生产换正式证书）")
    except OSError:
        add("WARN", "HTTPS", "8443 未监听，检查 local.odoo-https")

    # 7. 数据库管理器暴露
    list_db = "False"
    if os.path.exists(CONF):
        with open(CONF) as fh:
            for line in fh:
                if line.strip().startswith("list_db"):
                    list_db = line.split("=")[-1].strip()
    add("WARN" if list_db.lower() == "true" else "PASS", "数据库管理器",
        "list_db = %s（生产应为 False）" % list_db)

    # 8. 关键自研模块
    mods = ("pgt_trade", "pgt_ext", "pgt_asset", "pgt_industry")
    cur.execute(
        "select name, state from ir_module_module where name = any(%s)", (list(mods),)
    )
    state = dict(cur.fetchall())
    missing = [m for m in mods if state.get(m) != "installed"]
    add("PASS" if not missing else "BLOCKER", "自研模块",
        "齐备" if not missing else "缺 %s" % ",".join(missing))

    # 9. 防外联：IAP 挖掘类模块不应安装
    bad = one(
        "select count(*) from ir_module_module "
        "where state = 'installed' and name in ('crm_iap_mine', 'website_crm_iap_reveal')"
    )
    add("PASS" if not bad else "BLOCKER", "外联模块", "未装 IAP 挖掘" if not bad else "已装 %s 个" % bad)

    width = max(len(r[1]) for r in results)
    for level, item, detail in results:
        print("%-7s %-*s %s" % (level, width, item, detail))
    blockers = sum(1 for r in results if r[0] == "BLOCKER")
    print("\nBLOCKER %s / WARN %s / PASS %s" % (
        blockers,
        sum(1 for r in results if r[0] == "WARN"),
        sum(1 for r in results if r[0] == "PASS"),
    ))
    return 1 if blockers else 0


if __name__ == "__main__":
    sys.exit(main())
