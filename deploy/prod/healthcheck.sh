#!/bin/sh
# 生产存活自检：服务、证书、备份三件事，任何一件不对就以非 0 退出。
#
# 用 cron 每 5 分钟跑一次（root）：
#   */5 * * * * /opt/odoo/deploy/prod/healthcheck.sh >> /var/log/odoo/health.log 2>&1
# 配 ALERT_WEBHOOK 时会往群机器人推一条；没配就只写日志 + syslog，交给监控平台抓。
set -u

DOMAIN="${DOMAIN:-erp.example.com}"
# 允许分别覆盖：本地自签环境用 BASE_URL=https://localhost:8443 TLS_ADDR=localhost:8443 就能跑同一份脚本
BASE_URL="${BASE_URL:-https://${DOMAIN}}"
TLS_ADDR="${TLS_ADDR:-${DOMAIN}:443}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/odoo}"
MAX_BACKUP_AGE_H="${MAX_BACKUP_AGE_H:-30}"
ALERT_WEBHOOK="${ALERT_WEBHOOK:-}"
# 生产不要设这个；仅自签证书的本地/内网环境用 CURL_OPTS=-k 才能跑通同一份脚本
CURL_OPTS="${CURL_OPTS:-}"

FAIL=0
report() { printf '%s %s\n' "$1" "$2"; }

alert() {
    msg="$1"
    logger -t odoo-health "$msg" 2>/dev/null || true
    [ -n "$ALERT_WEBHOOK" ] || return 0
    curl -s -m 10 -H 'Content-Type: application/json' \
        -d "{\"msgtype\":\"text\",\"text\":{\"content\":\"[ERP] ${msg}\"}}" \
        "$ALERT_WEBHOOK" >/dev/null 2>&1 || true
}

# 1) 应用是否活着：打登录页，200 才算通
code=$(curl $CURL_OPTS -s -o /dev/null -w '%{http_code}' -m 15 "${BASE_URL}/web/login" 2>/dev/null)
if [ "$code" = "200" ]; then report OK "https 登录页 ${code}"; else
    report FAIL "https 登录页 ${code:-无响应}"; alert "登录页不可用（${code:-无响应}）"; FAIL=1
fi

# 2) 明文端口是否被挡住：能直连说明反代被绕过了
plain=$(curl $CURL_OPTS -s -o /dev/null -w '%{http_code}' -m 10 "${PLAIN_URL:-http://${DOMAIN}}/web/login" 2>/dev/null)
if [ "$plain" = "301" ] || [ "$plain" = "308" ]; then report OK "明文端口跳转 ${plain}"; else
    report FAIL "明文端口未跳转（${plain}）"; alert "HTTP 未强制跳转 HTTPS（${plain}）"; FAIL=1
fi

# 3) 数据库管理器是否封死
db=$(curl $CURL_OPTS -s -o /dev/null -w '%{http_code}' -m 10 "${BASE_URL}/web/database/manager" 2>/dev/null)
if [ "$db" = "404" ] || [ "$db" = "403" ]; then report OK "数据库管理器已封（${db}）"; else
    report FAIL "数据库管理器可访问（${db}）"; alert "数据库管理器暴露（${db}）"; FAIL=1
fi

# 4) 证书剩余天数：<14 天说明续期没跑，迟早全站告警
end=$(echo | openssl s_client -servername "$DOMAIN" -connect "${TLS_ADDR}" 2>/dev/null \
      | openssl x509 -noout -enddate 2>/dev/null | cut -d= -f2)
if [ -n "$end" ]; then
    left=$(( ( $(date -d "$end" +%s 2>/dev/null || date -j -f '%b %d %H:%M:%S %Y %Z' "$end" +%s) - $(date +%s) ) / 86400 ))
    if [ "$left" -ge 14 ]; then report OK "证书剩余 ${left} 天"; else
        report FAIL "证书仅剩 ${left} 天"; alert "TLS 证书仅剩 ${left} 天"; FAIL=1
    fi
else
    report FAIL "证书读取失败"; alert "TLS 证书读取失败"; FAIL=1
fi

# 5) 备份新鲜度：超过阈值说明 cron 没跑成
newest=$(find "$BACKUP_DIR" -maxdepth 2 -name 'db.dump' -mmin "-$(( MAX_BACKUP_AGE_H * 60 ))" 2>/dev/null | head -1)
if [ -n "$newest" ]; then report OK "备份在 ${MAX_BACKUP_AGE_H}h 内"; else
    report FAIL "${MAX_BACKUP_AGE_H}h 内没有新备份"; alert "备份超过 ${MAX_BACKUP_AGE_H}h 未更新"; FAIL=1
fi

# 6) 磁盘余量：低于 10% 时 Odoo 写不进附件，报错还很难懂
use=$(df -P /var/lib/odoo 2>/dev/null | awk 'NR==2 {gsub("%","",$5); print $5}')
if [ -n "$use" ]; then
    if [ "$use" -lt 90 ]; then report OK "数据盘占用 ${use}%"; else
        report FAIL "数据盘占用 ${use}%"; alert "数据盘占用 ${use}%"; FAIL=1
    fi
fi

[ "$FAIL" -eq 0 ] && report PASS "全部检查通过" || report FAIL "存在异常"
exit "$FAIL"
