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

# 4) 异地副本：备份与数据库同盘时，磁盘故障会同时丢。
#    iCloud 可用就同步到云端；不可用只告警，不影响本地备份成功。
OFFSITE_DIR="${OFFSITE_DIR:-$HOME/Library/Mobile Documents/com~apple~CloudDocs/pgt-erp-backups}"
if [ -d "$(dirname "$OFFSITE_DIR")" ]; then
    mkdir -p "$OFFSITE_DIR"
    if cp -R "$target" "$OFFSITE_DIR/" 2>/dev/null; then
        printf '%s 异地副本已同步 %s\n' "$(date '+%F %T')" "$OFFSITE_DIR/$(basename "$target")"
    else
        printf '%s 警告：异地副本同步失败，本地备份仍有效\n' "$(date '+%F %T')" >&2
    fi
    ls -1dt "$OFFSITE_DIR"/*/ 2>/dev/null | tail -n +$((KEEP + 1)) | while read -r old; do
        rm -rf "$old"
    done
else
    printf '%s 警告：未找到异地目录 %s，仅保留本地备份\n' "$(date '+%F %T')" "$OFFSITE_DIR" >&2
fi

# 5) 只保留最近 KEEP 份
ls -1dt "$BACKUP_DIR"/*/ 2>/dev/null | tail -n +$((KEEP + 1)) | while read -r old; do
    rm -rf "$old"
    printf '%s 清理旧备份 %s\n' "$(date '+%F %T')" "$old"
done
