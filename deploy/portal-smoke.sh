#!/bin/bash
# 门户隔离冒烟：真发 HTTP 请求，验证「只能看自己的单证」与「token 免登录」。
#
# 为什么不用 HttpCase：本仓库裁剪过 tests 目录，HttpCase 会让整个模块的
# 测试套件静默变成 0 条（同款问题见 deploy/prune-missing-assets.py 注释）。
# 这个脚本直接打真实端口，证据比单元测试更强。
set -eu

ODOO_DIR="/Users/carrey/Documents/odoo"
CONF="/Users/carrey/Documents/odoo.conf"
VENV="/Users/carrey/Documents/odoo-venv/bin/python"
BASE="${BASE:-http://127.0.0.1:8069}"
JAR="$(mktemp)"
FAIL=0

# 1) 准备数据：两个客户各一张报关单 + 门户账号（脚本落在 deploy/portal_prep.py）
PREP=$(cd "$ODOO_DIR" && "$VENV" odoo-bin shell -c "$CONF" -d pgt_erp --no-http \
    < deploy/portal_prep.py 2>/dev/null | grep -E '^(OWN_ID|OTHER_ID|TOKEN)=' || true)
if [ -z "$PREP" ]; then
    echo "FAIL 前置数据准备失败（检查 deploy/portal_prep.py 与数据库状态）"
    exit 1
fi
eval "$PREP"

# 2) 门户用户登录
if ! curl -s -c "$JAR" -X POST "$BASE/web/session/authenticate" -H 'Content-Type: application/json' \
    -d "{\"jsonrpc\":\"2.0\",\"params\":{\"db\":\"pgt_erp\",\"login\":\"portal_a\",\"password\":\"Portal@2026\"}}" \
    | grep -q '"uid"'; then
    echo "FAIL 门户账号登录失败"
    exit 1
fi
echo "OK   门户账号可登录"

# 3) 列表页只能出现自己的单证
LIST=$(curl -s -b "$JAR" "$BASE/my/declarations")
echo "$LIST" | grep -q "出口报关单" && echo "OK   列表页可访问" || { echo "FAIL 列表页异常"; FAIL=1; }
if echo "$LIST" | grep -q "冒烟客户 B"; then
    echo "FAIL 列表页泄漏他方客户"
    FAIL=1
else
    echo "OK   列表页无他方数据"
fi

# 4) 猜 id 访问别人的单证必须被挡
CODE=$(curl -s -o /tmp/other.html -w '%{http_code}' -b "$JAR" "$BASE/my/declarations/$OTHER_ID")
if [ "${CODE}" = "200" ] && grep -q "报关明细" /tmp/other.html; then
    echo "FAIL 越权读到他人单证（id=${OTHER_ID}）"
    FAIL=1
else
    echo "OK   越权访问被挡（HTTP ${CODE}）"
fi

# 5) 带 token 的分享链接应可免登录打开
CODE=$(curl -s -o /tmp/own.html -w '%{http_code}' "$BASE/my/declarations/$OWN_ID?access_token=$TOKEN")
if [ "${CODE}" = "200" ] && grep -q "报关明细" /tmp/own.html; then
    echo "OK   token 分享链接可读（200）"
else
    echo "FAIL token 链接异常（HTTP ${CODE}）"
    FAIL=1
fi

# 6) 伪造 token 必须被挡
CODE=$(curl -s -o /tmp/forged.html -w '%{http_code}' "$BASE/my/declarations/$OWN_ID?access_token=forged")
if [ "${CODE}" = "200" ] && grep -q "报关明细" /tmp/forged.html; then
    echo "FAIL 伪造 token 竟然可读"
    FAIL=1
else
    echo "OK   伪造 token 被挡（HTTP ${CODE}）"
fi

# 7) PDF 下载必须能出真文件（不是 0 字节，也不是 HTML 错误页）
PDF_FILE=/tmp/portal_decl.pdf
CODE=$(curl -s -o "$PDF_FILE" -w '%{http_code}' "$BASE/my/declarations/${OWN_ID}/pdf?access_token=${TOKEN}")
if [ "${CODE}" = "200" ] && [ "$(head -c 4 "$PDF_FILE")" = "%PDF" ] && [ -s "$PDF_FILE" ]; then
    echo "OK   PDF 下载可用（$(wc -c < "$PDF_FILE" | tr -d ' ') 字节）"
else
    echo "FAIL PDF 下载异常（HTTP ${CODE}）"
    FAIL=1
fi

rm -f "$JAR"
if [ "$FAIL" -eq 0 ]; then
    echo "PASS 门户隔离冒烟通过"
else
    echo "FAIL 门户隔离存在缺陷"
    exit 2
fi
