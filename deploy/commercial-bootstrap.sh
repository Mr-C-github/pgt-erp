#!/usr/bin/env bash
# 商用环境一次性收口：自助注册 b2b、讨论测试会话、自检与白标冒烟。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="${ODOO_VENV:-$HOME/Documents/odoo-venv}/bin/python"
CONF="${ODOO_CONF:-$HOME/Documents/odoo.conf}"
DB="${DB_NAME:-pgt_erp}"
BIN="${ODOO_BIN:-$ROOT/odoo-bin}"

say() { printf '%s\n' "$*"; }

if [ -x "$VENV" ] && [ -f "$BIN" ]; then
  say "== trim_login_and_discuss =="
  "$VENV" "$BIN" shell -c "$CONF" -d "$DB" --no-http <"$ROOT/deploy/trim_login_and_discuss.py"
else
  say "SKIP trim_login（Odoo 未配置）"
fi

say "== commercial-release =="
COMMERCIAL="${COMMERCIAL:-0}" bash "$ROOT/deploy/commercial-release.sh"

say "== branding-accept =="
bash "$ROOT/deploy/branding-accept.sh" || true

say "DONE commercial-bootstrap"