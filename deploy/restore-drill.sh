#!/bin/sh
# 备份恢复演练：把最新备份恢复到一个临时库，逐表核对条数与附件数量，再删库。
# 备份「能生成」不等于「能恢复」，这个脚本就是每年至少跑一次的验证。
set -eu

PGBIN="/Users/carrey/.local/pgsql/bin"
BACKUP_DIR="/Users/carrey/Documents/odoo-backups"
DB_USER="${DB_USER:-odoo}"
DB_HOST="${DB_HOST:-127.0.0.1}"
SRC_DB="${SRC_DB:-pgt_erp}"
CHECK_DB="pgt_erp_restore_check"
export PGPASSWORD="${DB_PASSWORD:-odoo}"

latest="$(ls -1dt "$BACKUP_DIR"/${SRC_DB}-* 2>/dev/null | head -1 || true)"
[ -n "$latest" ] || { echo "FAIL: 没有可用备份"; exit 1; }
[ -s "$latest/db.dump" ] || { echo "FAIL: $latest/db.dump 为空"; exit 1; }

echo "演练备份：$(basename "$latest")"

"$PGBIN/dropdb" -h "$DB_HOST" -U "$DB_USER" --if-exists "$CHECK_DB"
"$PGBIN/createdb" -h "$DB_HOST" -U "$DB_USER" "$CHECK_DB"
"$PGBIN/pg_restore" -h "$DB_HOST" -U "$DB_USER" -d "$CHECK_DB" --no-owner --no-privileges \
    "$latest/db.dump" >/dev/null 2>&1 || { echo "FAIL: pg_restore 出错"; exit 1; }

q() { "$PGBIN/psql" -h "$DB_HOST" -U "$DB_USER" -d "$1" -tAc "$2"; }

fail=0
for pair in "pgt_export_declaration:报关单" "account_move:会计凭证" "res_partner:往来单位" "product_template:产品"; do
    table="${pair%%:*}"; label="${pair##*:}"
    src="$(q "$SRC_DB" "select count(*) from $table")"
    dst="$(q "$CHECK_DB" "select count(*) from $table")"
    if [ "$src" = "$dst" ]; then
        echo "OK   $label $src"
    else
        echo "FAIL $label 源 $src / 恢复 $dst"; fail=1
    fi
done

# 附件必须落在 filestore 里才算完整
if [ -f "$latest/filestore.tar.gz" ]; then
    n="$(tar -tzf "$latest/filestore.tar.gz" | grep -c . || true)"
    echo "OK   附件归档条目 $n"
else
    echo "WARN 备份里没有 filestore.tar.gz"; fail=1
fi

"$PGBIN/dropdb" -h "$DB_HOST" -U "$DB_USER" "$CHECK_DB"
[ "$fail" -eq 0 ] && echo "PASS 备份可恢复" || { echo "FAIL 备份不可用"; exit 2; }
