#!/bin/sh
# 每日备份：数据库 dump + 附件目录，保留最近 7 份。
# 由 LaunchAgent local.odoo-backup 每天 02:30 触发；也可手工执行。
set -eu

ODOO_DIR="/Users/carrey/Documents/odoo"
DATA_DIR="/Users/carrey/Documents/odoo-data"
BACKUP_DIR="/Users/carrey/Documents/odoo-backups"
DB_NAME="${DB_NAME:-pgt_erp}"
DB_USER="${DB_USER:-odoo}"
DB_HOST="${DB_HOST:-127.0.0.1}"
KEEP=7
STAMP="$(date +%Y%m%d-%H%M%S)"

mkdir -p "$BACKUP_DIR"
target="$BACKUP_DIR/${DB_NAME}-${STAMP}"
mkdir -p "$target"

# 1) 数据库：自定义格式，恢复用 pg_restore -d
PGPASSWORD="${DB_PASSWORD:-odoo}" pg_dump \
    -h "$DB_HOST" -U "$DB_USER" -Fc -f "$target/db.dump" "$DB_NAME"

# 2) 附件：只打 filestore，不含 session/tmp
if [ -d "$DATA_DIR/filestore/$DB_NAME" ]; then
    tar -czf "$target/filestore.tar.gz" -C "$DATA_DIR/filestore" "$DB_NAME"
fi

# 3) 校验：dump 非空且可读
if [ ! -s "$target/db.dump" ]; then
    echo "$(date '+%F %T') 备份失败：db.dump 为空" >&2
    exit 1
fi
printf '%s 备份完成 %s（%s）\n' "$(date '+%F %T')" "$target" "$(du -sh "$target" | cut -f1)"

# 4) 只保留最近 KEEP 份
ls -1dt "$BACKUP_DIR"/*/ 2>/dev/null | tail -n +$((KEEP + 1)) | while read -r old; do
    rm -rf "$old"
    printf '%s 清理旧备份 %s\n' "$(date '+%F %T')" "$old"
done
