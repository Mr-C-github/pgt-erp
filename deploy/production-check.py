#!/usr/bin/env python3
"""上线前自检：一条命令列出仍依赖外部开通或默认值未改的项。

不读 Odoo 的 ORM，只查库与文件，避免为一次检查拉起服务。
退出码 0 = 无 BLOCKER；1 = 存在 BLOCKER。

商用交付：见 deploy/COMMERCIAL_READINESS.md；ECS 外围用 deploy/prod/preflight.sh。
环境变量：DB_NAME、ODOO_CONF、ADDONS_DIR、DATA_DIR、BACKUP_DIR、COMMERCIAL=1（启用商用 BLOCKER）。
"""

import ast
import datetime
import os
import re
import socket
import subprocess
import sys

import psycopg2

DB = os.environ.get("DB_NAME", "pgt_erp")
CONF = os.environ.get("ODOO_CONF", "/Users/carrey/Documents/odoo.conf")
BACKUP_DIR = os.environ.get("BACKUP_DIR", "/Users/carrey/Documents/odoo-backups")
DATA_DIR = os.environ.get("DATA_DIR", "/Users/carrey/Documents/odoo-data")
ADDONS_DIR = os.environ.get("ADDONS_DIR", "/Users/carrey/Documents/odoo/custom_addons")
COMMERCIAL = os.environ.get("COMMERCIAL", "0").strip() in ("1", "true", "yes")

results = []


def add(level, item, detail):
    results.append((level, item, detail))


def _conf_db_password():
    if os.environ.get("DB_PASSWORD"):
        return os.environ["DB_PASSWORD"]
    if os.path.exists(CONF):
        with open(CONF) as fh:
            for line in fh:
                line = line.strip()
                if line.startswith("db_password") and "=" in line:
                    return line.split("=", 1)[1].strip()
    return os.environ.get("DB_PASSWORD_DEFAULT", "odoo")


def main():
    db_host = os.environ.get("DB_HOST", "127.0.0.1")
    db_port = int(os.environ.get("DB_PORT", "5432"))
    db_user = os.environ.get("DB_USER", "odoo")
    conn = psycopg2.connect(
        dbname=DB, user=db_user, password=_conf_db_password(),
        host=db_host, port=db_port,
    )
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

    # 2. 支付渠道（芯片外贸 ERP 若不收在线款，无 enabled 为 WARN 而非 BLOCKER）
    enabled = one("select count(*) from payment_provider where state = 'enabled'")
    if enabled:
        add("PASS", "支付渠道", "%s 个已启用" % enabled)
    elif COMMERCIAL:
        add("WARN", "支付渠道", "0 个已启用（无门户在线收款时可接受）")
    else:
        add("BLOCKER", "支付渠道", "0 个已启用")

    # 3. 角色账号
    users = one("select count(*) from res_users where active and share = false")
    add("PASS" if users >= 4 else "WARN", "内部账号", "%s 个" % users)

    # 4. 备份：产物新鲜 + 定时任务真的在跑（只看产物会漏掉「每天静默失败」）
    newest = None
    if os.path.isdir(BACKUP_DIR):
        candidates = []
        for name in os.listdir(BACKUP_DIR):
            path = os.path.join(BACKUP_DIR, name)
            if name.startswith(DB + "-") and os.path.isdir(path):
                candidates.append(path)
            elif name.endswith(".dump") and os.path.isfile(path):
                candidates.append(path)
        if candidates:
            newest = max(os.path.getmtime(p) for p in candidates)
    if not newest:
        add("BLOCKER", "备份", "没有备份目录")
    else:
        age_h = (datetime.datetime.now().timestamp() - newest) / 3600.0
        add("PASS" if age_h < 26 else "BLOCKER", "备份", "最近一次 %.1f 小时前" % age_h)

    # 4b. 定时任务的退出码：2026-12-03 实测踩到，产物是手跑出来的，launchd 每天
    # 报 "Operation not permitted"（macOS 不授权 launchd 读 ~/Documents），
    # 只查文件时间会给出假 PASS。因此再看退出码与日志尾部的权限错误。
    job = "local.odoo-backup"
    try:
        out = subprocess.run(
            ["launchctl", "print", "gui/%d/%s" % (os.getuid(), job)],
            capture_output=True, text=True, timeout=5,
        )
        match = re.search(r"last exit code = (\d+)", out.stdout or "")
        if not match:
            add("WARN", "备份任务", "读不到 %s 的退出码" % job)
        elif match.group(1) == "0":
            add("PASS", "备份任务", "%s 上次退出码 0" % job)
        else:
            add("BLOCKER", "备份任务",
                "%s 上次退出码 %s（产物可能是手跑的，定时任务没在备）" % (job, match.group(1)))
    except (FileNotFoundError, subprocess.TimeoutExpired):
        add("WARN", "备份任务", "非 macOS 或 launchctl 不可用，跳过退出码检查")

    log_path = os.path.join(DATA_DIR, "backup.log")
    if os.path.exists(log_path):
        with open(log_path, encoding="utf-8", errors="ignore") as fh:
            lines = [line for line in fh.readlines() if line.strip()]
        last_ok = max((i for i, line in enumerate(lines) if "备份完成" in line), default=-1)
        last_denied = max((i for i, line in enumerate(lines)
                           if "Operation not permitted" in line), default=-1)
        # 只看「最后一次失败是否晚于最后一次成功」：历史里的旧报错不该一直挂着
        if last_denied > last_ok:
            add("BLOCKER", "备份日志", "最近一次写入是权限拒绝（macOS 未授权访问 ~/Documents）")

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
    mods = (
        "pgt_trade", "pgt_ext", "pgt_asset", "pgt_industry",
        "pgt_portal", "pgt_intercompany", "pgt_nav", "pgt_branding",
    )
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

    # 10. 门户隔离规则：没有记录规则等于客户能翻到别家的单证
    portal_rule = one(
        "select count(*) from ir_rule r join ir_model m on m.id = r.model_id "
        "where m.model = 'pgt.export.declaration' "
        "and r.domain_force like '%commercial_partner_id%'"
    )
    add("PASS" if portal_rule else "BLOCKER", "门户隔离规则",
        "%s 条" % portal_rule if portal_rule else "缺失，客户可读到别家单证")

    # 11. 多主体隔离规则：自定义模型不会自动获得多公司规则
    mc_rules = one(
        "select count(*) from ir_rule r join ir_model m on m.id = r.model_id "
        "where m.model in ('pgt.export.declaration', 'pgt.fx.receipt', "
        "'pgt.input.invoice', 'pgt.tax.refund', 'pgt.agent.statement') "
        "and r.domain_force like '%company_ids%'"
    )
    add("PASS" if mc_rules >= 5 else "WARN", "多主体隔离规则", "%s 条" % mc_rules)

    # 12. 审计留痕是否真的在写
    audit = one(
        "select count(*) from pgt_audit_log "
        "where create_date > now() - interval '7 days'"
    ) if one("select to_regclass('public.pgt_audit_log')") else None
    if audit is None:
        add("WARN", "审计留痕", "表不存在，pgt_ext 未升级到含留痕版本")
    else:
        add("PASS" if audit else "WARN", "审计留痕", "近 7 天 %s 条" % audit)

    # 13. 离岸主体账套完整性：没科目/没汇率会让折算静默退化成 1:1
    companies = one("select count(*) from res_company")
    if companies > 1:
        broken = one(
            "select count(*) from res_company c where not exists ("
            "  select 1 from account_account a join account_account_res_company_rel r"
            "    on r.account_account_id = a.id where r.res_company_id = c.id)"
        )
        no_rate = one(
            "select count(*) from res_company c where not exists ("
            "  select 1 from res_currency_rate r where r.company_id = c.id)"
        )
        add("PASS" if not broken else "BLOCKER", "多主体科目",
            "%s 个主体缺科目表" % broken if broken else "齐备")
        add("PASS" if not no_rate else "WARN", "多主体汇率",
            "%s 个主体无汇率，折算会退化为 1:1" % no_rate if no_rate else "齐备")

    # 14. 服务只挂生产库：多库时匿名链接会落到第一个库
    db_name = ""
    if os.path.exists(CONF):
        with open(CONF) as fh:
            for line in fh:
                if line.strip().startswith("db_name"):
                    db_name = line.split("=")[-1].strip()
    if "," in db_name:
        add("WARN", "服务库范围", "db_name 含多库（%s），匿名链接可能落到错库" % db_name)
    else:
        add("PASS", "服务库范围", db_name or "未限制（生产应指定单一库）")

    # --- 商用交付（COMMERCIAL=1 时多项 WARN 升为 BLOCKER）---
    def sev(blocker_detail, warn_detail, is_blocker):
        return ("BLOCKER", blocker_detail) if is_blocker else ("WARN", warn_detail)

    commercial_block = COMMERCIAL

    enterprise = one(
        "select coalesce(string_agg(name, ', ' order by name), '') "
        "from ir_module_module where state = 'installed' "
        "and (license ilike '%OEEL%' or license ilike '%OPL%')"
    )
    if enterprise:
        add("BLOCKER", "企业版模块",
            "已装付费授权模块: %s（商用 CE 交付不得含 Enterprise/OPL）" % enterprise)
    else:
        add("PASS", "企业版模块", "无 OEEL/OPL 已装模块")

    bad_xmlid = 0
    if os.path.isdir(ADDONS_DIR):
        for root, _dirs, files in os.walk(ADDONS_DIR):
            for fname in files:
                if not fname.endswith((".xml", ".csv", ".py")):
                    continue
                path = os.path.join(root, fname)
                try:
                    with open(path, encoding="utf-8") as fh:
                        body = fh.read()
                except OSError:
                    continue
                if "pgt_ext.group_approver" in body or "pgt_ext.group_document_manager" in body:
                    bad_xmlid += 1
    if bad_xmlid:
        add("BLOCKER", "组外部 ID 一致性",
            "仍有 %s 个文件引用 pgt_ext.group_*（会破坏全新库安装）" % bad_xmlid)
    else:
        add("PASS", "组外部 ID 一致性", "无 pgt_ext.group_* 残留")

    pgt_mods = sorted(
        d for d in os.listdir(ADDONS_DIR)
        if d.startswith("pgt_") and os.path.isdir(os.path.join(ADDONS_DIR, d))
    ) if os.path.isdir(ADDONS_DIR) else []
    license_bad = []
    for mod in pgt_mods:
        manifest = os.path.join(ADDONS_DIR, mod, "__manifest__.py")
        if not os.path.isfile(manifest):
            license_bad.append("%s(无 manifest)" % mod)
            continue
        with open(manifest, encoding="utf-8") as fh:
            try:
                data = ast.literal_eval(fh.read())
            except (SyntaxError, ValueError):
                license_bad.append("%s(manifest 解析失败)" % mod)
                continue
        lic = (data.get("license") or "").strip()
        if lic != "LGPL-3":
            license_bad.append("%s(%s)" % (mod, lic or "未声明"))
    if license_bad:
        add("BLOCKER", "自研许可证声明",
            "应为 LGPL-3: %s" % ", ".join(license_bad))
    else:
        add("PASS", "自研许可证声明",
            "%s 个模块均为 LGPL-3" % len(pgt_mods) if pgt_mods else "未找到 addons")

    conf_opts = {}
    if os.path.exists(CONF):
        with open(CONF) as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                conf_opts[key.strip()] = val.strip()

    admin_pw = conf_opts.get("admin_passwd", "")
    weak_admin = admin_pw.lower() in ("", "admin", "odoo", "password", "123456")
    lvl, detail = sev(
        "admin_passwd 仍为弱口令或空",
        "生产应轮换强口令（商用合同交付前必做）",
        commercial_block and weak_admin,
    )
    if weak_admin:
        add(lvl, "主控口令强度", detail)
    else:
        add("PASS", "主控口令强度", "已设置非默认口令")

    dbfilter = conf_opts.get("dbfilter", "")
    if not dbfilter and commercial_block:
        add("BLOCKER", "库过滤", "dbfilter 未设置，多库环境可被 Host 头误路由")
    elif not dbfilter:
        add("WARN", "库过滤", "dbfilter 未设置（本地可接受）")
    else:
        add("PASS", "库过滤", dbfilter[:40])

    proxy = conf_opts.get("proxy_mode", "").lower()
    if proxy != "true" and commercial_block:
        add("BLOCKER", "反代模式", "proxy_mode 应为 True（nginx 后拿不到真实 IP）")
    elif proxy != "true":
        add("WARN", "反代模式", "proxy_mode = %s" % (proxy or "未设置"))
    else:
        add("PASS", "反代模式", "proxy_mode = True")

    workers = conf_opts.get("workers", "0")
    try:
        wn = int(workers)
    except ValueError:
        wn = 0
    if wn < 1 and commercial_block:
        add("BLOCKER", "Worker 进程", "workers=%s（生产应 >=1）" % workers)
    elif wn < 1:
        add("WARN", "Worker 进程", "workers=0 仅适合开发")
    else:
        add("PASS", "Worker 进程", "workers=%s" % workers)

    signup = one(
        "select value from ir_config_parameter where key = 'auth_signup.invitation_scope'"
    )
    if signup == "b2c":
        add("BLOCKER", "自助注册", "auth_signup.invitation_scope=b2c，门户可被任意注册")
    elif signup in (None, ""):
        add("WARN", "自助注册", "未读取 invitation_scope")
    else:
        add("PASS", "自助注册", "invitation_scope=%s" % signup)

    passkey = one(
        "select count(*) from ir_module_module "
        "where name in ('auth_passkey', 'auth_passkey_portal') and state = 'installed'"
    )
    add("PASS" if not passkey else "BLOCKER", "通行密钥模块",
        "未安装" if not passkey else "已装 %s 个（商用建议卸载）" % passkey)

    admins = one(
        "select count(*) from res_users u "
        "join res_groups_users_rel r on r.uid = u.id "
        "join res_groups g on g.id = r.gid "
        "where u.active and g.id = (select res_id from ir_model_data "
        "where module='base' and name='group_system' limit 1)"
    )
    if admins > 3:
        lvl = "BLOCKER" if commercial_block else "WARN"
        add(lvl, "系统管理员账号", "%s 个（建议 ≤2 日常 + 1 break-glass）" % admins)
    elif admins >= 1:
        add("PASS", "系统管理员账号", "%s 个" % admins)
    else:
        add("BLOCKER", "系统管理员账号", "0 个")

    test_pay = one(
        "select coalesce(string_agg(code, ', '), '') from payment_provider "
        "where state = 'enabled' and code in ('demo', 'test', 'none')"
    )
    if test_pay:
        add("BLOCKER", "支付渠道", "已启用测试/演示 provider: %s" % test_pay)
    elif enabled:
        pass  # 已在 §2 记 PASS
    else:
        pass

    base_url = one("select value from ir_config_parameter where key = 'web.base.url'") or ""
    if commercial_block and base_url and "localhost" in base_url:
        add("BLOCKER", "对外 URL", "web.base.url=%s" % base_url)
    elif base_url:
        add("PASS", "对外 URL", base_url[:60])
    else:
        add("WARN", "对外 URL", "web.base.url 未设置")

    try:
        powered = one(
            "select count(*) from ir_ui_view where type = 'qweb' "
            "and coalesce(arch_db, '') ilike '%Powered by%Odoo%'"
        )
        add("PASS" if not powered else "WARN", "QWeb 推广文案",
            "无 Powered by Odoo 模板残留" if not powered else "%s 个视图仍含 Powered by Odoo" % powered)
    except Exception as exc:
        add("WARN", "QWeb 推广文案", "跳过: %s" % exc.__class__.__name__)

    # 商用：表在且 mixin 已接线即可；0 条仅提示交付时走一笔验收单
    if audit is not None and audit == 0 and commercial_block:
        add("WARN", "审计验收样例",
            "近 7 天 0 条，签约交付前建议走一笔审批/改状态以留存样例记录")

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
