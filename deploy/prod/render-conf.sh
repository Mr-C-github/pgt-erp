#!/bin/sh
# 渲染生产配置：模板进仓库，口令只从环境变量来，产物权限 600。
#
# 用法：
#   ADMIN_PASSWD='...' DB_PASSWORD='...' ./deploy/prod/render-conf.sh /etc/odoo/odoo.conf
#
# workers 默认按 2*CPU+1；容器里 nproc 可能读到宿主机核数，必要时用 WORKERS 覆盖。
set -eu

DEST="${1:-/etc/odoo/odoo.conf}"
TM=$(dirname "$0")/odoo.conf.tmpl

: "${ADMIN_PASSWD:?必须设置 ADMIN_PASSWD（数据库管理器主密码）}"
: "${DB_PASSWORD:?必须设置 DB_PASSWORD（odoo 数据库口令）}"
WORKERS="${WORKERS:-$(( $(nproc 2>/dev/null || sysctl -n hw.ncpu) * 2 + 1 ))}"

# 主密码会进命令行与日志，长度不够直接拒，别把弱口令带上线
if [ "${#ADMIN_PASSWD}" -lt 16 ]; then
    echo "FAIL ADMIN_PASSWD 少于 16 位" >&2
    exit 1
fi
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT

# 用 | 作分隔符：口令里允许出现 / & 等 sed 敏感字符，但 | 由渲染前统一拒绝
case "${ADMIN_PASSWD}${DB_PASSWORD}" in
    *"|"*) echo "FAIL 口令不得包含 | 字符" >&2; exit 1 ;;
esac

sed -e "s|__ADMIN_PASSWD__|${ADMIN_PASSWD}|g" \
    -e "s|__DB_PASSWORD__|${DB_PASSWORD}|g" \
    -e "s|__WORKERS__|${WORKERS}|g" \
    "$TM" > "$tmp"

[ -s "$tmp" ] || { echo "FAIL 渲染结果为空" >&2; exit 1; }
if grep -q '__[A-Z_]*__' "$tmp"; then
    echo "FAIL 仍有未替换的占位符：" >&2
    grep -o '__[A-Z_]*__' "$tmp" | sort -u >&2
    exit 1
fi

install -m 600 "$tmp" "$DEST"
echo "OK 已写入 ${DEST}（workers=${WORKERS}）"
