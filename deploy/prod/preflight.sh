#!/bin/sh
# 发布前预检：在目标服务器上跑一次，全绿才允许切换域名。
#
# 与本机 deploy/production-check.py 的分工：
#   production-check.py  查 Odoo 内部状态（权限组、率表、库范围、审计规则）
#   COMMERCIAL=1         商用 BLOCKER（见 deploy/COMMERCIAL_READINESS.md）
#   preflight.sh         查服务器外围（配置权限、nginx、端口暴露、证书、备份）
#
# 用法：DOMAIN=erp.example.com ODOO_CONF=/etc/odoo/odoo.conf \
#       ODOO_BIN=/opt/odoo/odoo-bin ODOO_VENV=/opt/odoo/venv ./preflight.sh
set -u

DOMAIN="${DOMAIN:-}"
ODOO_CONF="${ODOO_CONF:-/etc/odoo/odoo.conf}"
ODOO_BIN="${ODOO_BIN:-/opt/odoo/odoo-bin}"
ODOO_VENV="${ODOO_VENV:-/opt/odoo/venv}"
APP_DIR="${APP_DIR:-/opt/odoo}"
DB_NAME="${DB_NAME:-pgt_erp}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/odoo}"
MAX_BACKUP_AGE_H="${MAX_BACKUP_AGE_H:-30}"

FAIL=0
say() { printf '%-5s %-14s %s\n' "$1" "$2" "$3"; }
bad() { say FAIL "$1" "$2"; FAIL=1; }
ok() { say OK "$1" "$2"; }

[ -n "$DOMAIN" ] || { echo "必须设置 DOMAIN"; exit 2; }
[ "$DOMAIN" = "erp.example.com" ] && bad 域名 "仍是占位域名 $DOMAIN"

# 1) 配置文件：不许世界可读，不许留着开发开关
if [ -f "$ODOO_CONF" ]; then
    perm=$(ls -l "$ODOO_CONF" | awk '{print $1}')
    case "$perm" in
        -rw-------) ok 配置权限 "$perm" ;;
        *) bad 配置权限 "$perm（应为 -rw-------）" ;;
    esac
    grep -qE '^list_db *= *False' "$ODOO_CONF" && ok 库列表 "list_db = False" \
        || bad 库列表 "list_db 未关闭，数据库管理器可被枚举"
    grep -qE '^proxy_mode *= *True' "$ODOO_CONF" && ok 反代模式 "proxy_mode = True" \
        || bad 反代模式 "proxy_mode 未开启，来访 IP 全是 127.0.0.1"
    grep -qE '^workers *= *[1-9]' "$ODOO_CONF" && ok 进程数 "$(grep -E '^workers' "$ODOO_CONF")" \
        || bad 进程数 "workers=0 是单进程线程模式，并发会互相阻塞"
    grep -qE '^http_interface *= *127\.0\.0\.1' "$ODOO_CONF" \
        && ok 监听范围 "仅环回" || bad 监听范围 "应只监听 127.0.0.1"
else
    bad 配置文件 "$ODOO_CONF 不存在"
fi

# 2) nginx 语法
if command -v nginx >/dev/null 2>&1; then
    if nginx -t >/dev/null 2>&1; then ok nginx 配置 "语法通过"; else
        bad nginx 配置 "$(nginx -t 2>&1 | tail -1)" ; fi
else
    bad nginx "未安装 nginx"
fi

# 3) 8069 不得对外监听
if command -v ss >/dev/null 2>&1; then
    exposed=$(ss -ltn 2>/dev/null | awk '{print $4}' | grep -E ':8069$' | grep -v '^127\.0\.0\.1:' | head -1)
    [ -n "$exposed" ] && bad 端口暴露 "8069 监听在 ${exposed}" || ok 端口暴露 "8069 未对外"
fi

# 4) 证书：不能是自签 CN=localhost，剩余天数要够
end=$(echo | openssl s_client -servername "$DOMAIN" -connect "${DOMAIN}:443" 2>/dev/null \
      | openssl x509 -noout -enddate 2>/dev/null | cut -d= -f2)
subj=$(echo | openssl s_client -servername "$DOMAIN" -connect "${DOMAIN}:443" 2>/dev/null \
      | openssl x509 -noout -subject 2>/dev/null)
if [ -n "$end" ]; then
    case "$subj" in
        *localhost*) bad 证书 "$subj 仍是自签 localhost" ;;
        *) ok 证书 "$subj" ;;
    esac
    left=$(( ( $(date -d "$end" +%s 2>/dev/null || date -j -f '%b %d %H:%M:%S %Y %Z' "$end" +%s) - $(date +%s) ) / 86400 ))
    [ "$left" -ge 14 ] && ok 证书有效期 "剩 ${left} 天" || bad 证书有效期 "仅剩 ${left} 天"
else
    bad 证书 "读不到 ${DOMAIN}:443 的证书"
fi

# 5) 三个对外行为
code=$(curl -s -o /dev/null -w '%{http_code}' -m 15 "https://${DOMAIN}/web/login")
[ "$code" = "200" ] && ok HTTPS "登录页 200" || bad HTTPS "登录页 ${code}"

plain=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "http://${DOMAIN}/web/login")
case "$plain" in 301|308) ok 强制跳转 "HTTP ${plain}" ;; *) bad 强制跳转 "HTTP ${plain} 未跳转" ;; esac

db=$(curl -s -o /dev/null -w '%{http_code}' -m 10 "https://${DOMAIN}/web/database/manager")
case "$db" in 403|404) ok 库管理器 "已封 ${db}" ;; *) bad 库管理器 "可访问 ${db}" ;; esac

# 6) 备份新鲜度
if find "$BACKUP_DIR" -maxdepth 2 -name 'db.dump' -mmin "-$(( MAX_BACKUP_AGE_H * 60 ))" 2>/dev/null | grep -q .; then
    ok 备份 "${MAX_BACKUP_AGE_H}h 内有新备份"
else
    bad 备份 "${MAX_BACKUP_AGE_H}h 内没有新备份"
fi

# 7) 业务层：断链审计 + 角色验收
cd "$APP_DIR" 2>/dev/null || { bad 应用目录 "$APP_DIR 不存在"; }
if [ -x "${ODOO_VENV}/bin/python" ] && [ -f "$ODOO_BIN" ]; then
    out=$("${ODOO_VENV}/bin/python" "$ODOO_BIN" shell -c "$ODOO_CONF" -d "$DB_NAME" --no-http \
          < deploy/audit-closure.py 2>&1 | tail -1)
    case "$out" in
        *"共 0 条"*) ok 断链审计 "$out" ;;
        *) bad 断链审计 "$out" ;;
    esac
    out=$("${ODOO_VENV}/bin/python" "$ODOO_BIN" shell -c "$ODOO_CONF" -d "$DB_NAME" --no-http \
          < deploy/release-check-roles.py 2>&1 | tail -1)
    case "$out" in
        *"不符合 0 条"*) ok 角色验收 "$out" ;;
        *) bad 角色验收 "$out" ;;
    esac
else
    bad 运行环境 "找不到 ${ODOO_VENV}/bin/python 或 $ODOO_BIN"
fi

[ "$FAIL" -eq 0 ] && echo "PASS 可以发布" || { echo "FAIL 存在未通过项"; exit 1; }
