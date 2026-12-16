#!/usr/bin/env bash
# 商用发布前串联自检（本机，Odoo 已配置且库可连）。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export ODOO_CONF="${ODOO_CONF:-$HOME/Documents/odoo.conf}"
export ADDONS_DIR="${ADDONS_DIR:-$ROOT/custom_addons}"
export DB_NAME="${DB_NAME:-pgt_erp}"
PY="${ODOO_VENV:-$HOME/Documents/odoo-venv}/bin/python"

say() { printf '%s\n' "$*"; }

[ -x "$PY" ] || PY=python3

say "== production-check (COMMERCIAL=1) =="
COMMERCIAL=1 "$PY" "$ROOT/deploy/production-check.py" || ec=$?
ec=${ec:-0}
if [ "$ec" -ne 0 ]; then
  say "BLOCKER 未清零，停止"
  exit "$ec"
fi

if curl -sf -o /dev/null --connect-timeout 2 "http://127.0.0.1:8069/web/login" 2>/dev/null; then
  say "== pgt-nav-accept =="
  bash "$ROOT/deploy/pgt-nav-accept.sh"
else
  say "== 跳过 pgt-nav-accept（8069 未起）=="
fi

say "== addons 打包校验 =="
mods=(pgt_trade pgt_ext pgt_asset pgt_industry pgt_intercompany pgt_portal pgt_nav pgt_branding)
for m in "${mods[@]}"; do
  [ -f "$ADDONS_DIR/$m/__manifest__.py" ] || {
    say "缺少 $m"
    exit 1
  }
done
say "OK   8 个 pgt_* manifest 齐备"

if curl -sf -o /dev/null --connect-timeout 2 "http://127.0.0.1:8069/web/login" 2>/dev/null; then
  say "== branding-accept =="
  bash "$ROOT/deploy/branding-accept.sh"
fi
say "提示: tar czf pgt_addons.tgz -C $ADDONS_DIR ${mods[*]}"
say "PASS 可进行 ECS 上传与 deploy-erp-upgrade.sh"