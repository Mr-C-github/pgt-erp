#!/usr/bin/env bash
# pgt_nav 左轨冒烟：资源进包 + 桌面壳层关键样式（需本机 Odoo 已起、管理员可建 session）
set -euo pipefail

BASE="${BASE:-http://127.0.0.1:8069}"
DB="${DB:-pgt_erp}"
ODOO_DIR="${ODOO_DIR:-/Users/carrey/Documents/odoo}"
CONF="${CONF:-/Users/carrey/Documents/odoo.conf}"
VENV="${VENV:-/Users/carrey/Documents/odoo-venv/bin/python}"
FAIL=0

say() { printf '%s\n' "$*"; }

say "== 模块状态 =="
STATE=$("$VENV" "$ODOO_DIR/odoo-bin" shell -c "$CONF" -d "$DB" --no-http <<'PY' 2>/dev/null | tail -1
print(env['ir.module.module'].search([('name','=','pgt_nav')]).state or 'missing')
PY
)
if [ "$STATE" != "installed" ]; then
  say "FAIL pgt_nav 未安装（当前: $STATE）"
  exit 1
fi
VER=$("$VENV" "$ODOO_DIR/odoo-bin" shell -c "$CONF" -d "$DB" --no-http <<'PY' 2>/dev/null | tail -1
m = env['ir.module.module'].search([('name','=','pgt_nav')], limit=1)
print(m.latest_version or 'unknown')
PY
)
say "OK   pgt_nav installed ($VER)"

say "== 资源包 =="
WEB_HTML=$(mktemp)
SID=$("$VENV" "$ODOO_DIR/odoo-bin" shell -c "$CONF" -d "$DB" --no-http <<'PY' 2>/dev/null | tail -1
from odoo import http
s = http.root.session_store.new()
s.update({
    'db': 'pgt_erp',
    'uid': 2,
    'login': 'admin',
    'session_token': env['res.users'].browse(2)._compute_session_token(s.sid),
})
http.root.session_store.save(s)
print(s.sid)
PY
)
curl -s -b "session_id=$SID" -o "$WEB_HTML" "$BASE/web"
ASSET=$(grep -oE '/web/assets/[a-f0-9]+/web\.assets_web\.min\.js' "$WEB_HTML" | head -1)
if [ -z "$ASSET" ]; then
  say "FAIL 未解析 web.assets_web.min.js"
  FAIL=1
else
  JS_OK=$(curl -s -b "session_id=$SID" "$BASE$ASSET" | python3 -c "import sys; b=sys.stdin.buffer.read(); sys.exit(0 if (b'PgtLeftNav' in b and b'PgtShellSync' in b and b'pgt_nav_utils' in b) else 1)" && echo yes || echo no)
  if [ "$JS_OK" = "yes" ]; then
    say "OK   bundle 含 pgt_nav 前端 (LeftNav+ShellSync)"
  else
    say "FAIL bundle 缺少 pgt_nav（可 -u pgt_nav 后清 assets 缓存）"
    FAIL=1
  fi
  CSS=$(grep -oE '/web/assets/[a-f0-9]+/web\.assets_web(\.min)?\.css' "$WEB_HTML" | head -1)
  if [ -z "$CSS" ]; then
    say "WARN /web 未解析 CSS 包（可强刷或确认 Odoo 已起且无多实例抢 8069）"
  else
    CSS_OK=$(curl -s -b "session_id=$SID" "$BASE$CSS" | python3 -c "import sys; b=sys.stdin.buffer.read(); sys.exit(0 if (len(b) > 1000 and b'pgt_left_nav' in b) else 1)" && echo yes || echo no)
    if [ "$CSS_OK" = "yes" ]; then
      say "OK   bundle 含 pgt_nav 样式"
    else
      say "FAIL bundle CSS 缺少 pgt_nav（升级后需重启 Odoo 并 clear_cache assets）"
      FAIL=1
    fi
  fi
fi
rm -f "$WEB_HTML"

say "== 壳层（HTML 含左轨类名需浏览器；此处仅 HTTP 200） =="
CODE=$(curl -s -o /dev/null -w "%{http_code}" -b "session_id=$SID" "$BASE/odoo")
if [ "$CODE" = "200" ] || [ "$CODE" = "303" ]; then
  say "OK   /odoo HTTP $CODE"
else
  say "FAIL /odoo HTTP $CODE"
  FAIL=1
fi

exit "$FAIL"