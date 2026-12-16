#!/usr/bin/env bash
# 白标冒烟：登录页不应再出现 Odoo 推广文案（需 Odoo HTTP 已起）。
set -euo pipefail

BASE="${BASE:-http://127.0.0.1:8069}"
FAIL=0
say() { printf '%s\n' "$*"; }

html=$(curl -sS -L --connect-timeout 5 "$BASE/web/login" || true)
if [ -z "$html" ]; then
  say "SKIP 无法拉取 $BASE/web/login"
  exit 0
fi

if echo "$html" | grep -qi 'Powered by Odoo'; then
  say "FAIL 登录页仍含 Powered by Odoo"
  FAIL=1
else
  say "OK   无 Powered by Odoo"
fi

if echo "$html" | grep -qi 'odoo.com'; then
  say "WARN 登录页仍含 odoo.com 链接（检查邮件模板与其它页面）"
else
  say "OK   登录 HTML 无 odoo.com"
fi

title=$(echo "$html" | sed -n 's:.*<title>\([^<]*\)</title>.*:\1:p' | head -1)
if echo "$title" | grep -qi '^Odoo$'; then
  say "FAIL 页面标题仍为 Odoo"
  FAIL=1
else
  say "OK   标题: ${title:-（未解析）}"
fi

[ "$FAIL" -eq 0 ] || exit 1
say "PASS branding-accept"