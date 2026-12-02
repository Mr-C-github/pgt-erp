#!/bin/sh
# 备份恢复演练：验证「能恢复」这件事本身。
#
# 修过的坑（2026-12-02）：原脚本拿「最新已有备份」恢复到临时库，再跟「实时库」比条数。
# 只要备份之后有人录单，条数必然不等 → 报 FAIL，与备份能否恢复无关。
# 实测踩到：报关单 源 8 / 恢复 2，其实是源库在备份后新增了 6 单。
#
# 现在的两段验证：
#   A. 现场 dump 一份 → 恢复 → 与源库逐表精确比对（证明 dump/restore 路径无损）
#   B. 最新定时备份 → 恢复 → 检查关键表存在且非空（证明定时产物没坏，不与实时库比数）
set -eu

PGBIN="/Users/carrey/.local/pgsql/bin"
BACKUP_DIR="/Users/carrey/Documents/odoo-backups"
DB_USER="${DB_USER:-odoo}"
DB_HOST="${DB_HOST:-127.0.0.1}"
SRC_DB="${SRC_DB:-pgt_erp}"
CHECK_DB="pgt_erp_restore_check"
export PGPASSWORD="${DB_PASSWORD:-odoo}"

STAMP="$(date +%Y%m%d-%H%M%S)"
TMP_DIR="$(mktemp -d)"
fail=0

q() { "$PGBIN/psql" -h "$DB_HOST" -U "$DB_USER" -d "$1" -tAc "$2"; }

cleanup() {
    "$PGBIN/dropdb" -h "$DB_HOST" -U "$DB_USER" --if-exists "$CHECK_DB" >/dev/null 2>&1 || true
    rm -rf "$TMP_DIR"
}
trap cleanup EXIT

# ---------- A. 现场 dump → 恢复 → 精确比对 ----------
FRESH="$TMP_DIR/fresh.dump"
"$PGBIN/pg_dump" -h "$DB_HOST" -U "$DB_USER" -Fc -d "$SRC_DB" -f "$FRESH"
[ -s "$FRESH" ] || { echo "FAIL 现场 dump 为空"; exit 1; }

"$PGBIN/dropdb" -h "$DB_HOST" -U "$DB_USER" --if-exists "$CHECK_DB"
"$PGBIN/createdb" -h "$DB_HOST" -U "$DB_USER" "$CHECK_DB"
"$PGBIN/pg_restore" -h "$DB_HOST" -U "$DB_USER" -d "$CHECK_DB" --no-owner --no-privileges \
    "$FRESH" >/dev/null 2>&1 || { echo "FAIL pg_restore 出错"; exit 1; }

echo "A 段：现场恢复（${STAMP}）"
for pair in "pgt_export_declaration:报关单" "account_move:会计凭证" \
            "res_partner:往来单位" "product_template:产品" \
            "pgt_intercompany_deal:内部对开单" "pgt_audit_log:审计日志"; do
    table="${pair%%:*}"; label="${pair##*:}"
    src="$(q "$SRC_DB" "select count(*) from $table")"
    dst="$(q "$CHECK_DB" "select count(*) from $table")"
    if [ "$src" = "$dst" ]; then
        echo "OK   $label $src"
    else
        echo "FAIL $label 源 $src / 恢复 $dst"
        fail=1
    fi
done

# ---------- B. 定时备份产物本身是否可恢复 ----------
latest="$(ls -1dt "$BACKUP_DIR"/${SRC_DB}-* 2>/dev/null | head -1 || true)"
if [ -z "$latest" ] || [ ! -s "$latest/db.dump" ]; then
    echo "WARN 没有定时备份产物，B 段跳过"
    fail=1
else
    echo "B 段：定时备份 $(basename "$latest")"
    "$PGBIN/dropdb" -h "$DB_HOST" -U "$DB_USER" --if-exists "$CHECK_DB"
    "$PGBIN/createdb" -h "$DB_HOST" -U "$DB_USER" "$CHECK_DB"
    if ! "$PGBIN/pg_restore" -h "$DB_HOST" -U "$DB_USER" -d "$CHECK_DB" \
            --no-owner --no-privileges "$latest/db.dump" >/dev/null 2>&1; then
        echo "FAIL 定时备份无法恢复"
        fail=1
    else
        # 不与实时库比条数：备份之后新录的单据不该算作恢复失败
        for table in pgt_export_declaration account_move res_partner; do
            rows="$(q "$CHECK_DB" "select count(*) from $table")"
            if [ "$rows" -gt 0 ]; then
                echo "OK   定时备份 $table $rows 行可读"
            else
                echo "FAIL 定时备份 $table 为空，疑似备份时已出错"
                fail=1
            fi
        done
        if [ -f "$latest/filestore.tar.gz" ]; then
            n="$(tar -tzf "$latest/filestore.tar.gz" | grep -c . || true)"
            echo "OK   定时备份附件归档 $n 条"
        else
            echo "WARN 定时备份缺 filestore.tar.gz"
            fail=1
        fi
    fi
fi

[ "$fail" -eq 0 ] && echo "PASS 备份可恢复" || { echo "FAIL 备份不可用"; exit 2; }
