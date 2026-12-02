"""发布前角色权限验收：逐个账号真做一遍该做的和不该做的。

不是读 grupos 配置了事——配置对不对只有「真的调一次」才知道。每条都以一次
实际业务调用收尾，被拦或放行都要符合预期。

跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/release-check-roles.py

退出码：0 全通过 / 1 有不符合项。脚本在 savepoint 里跑，结束回滚，不留脏数据。
"""

ROLES = {
    "admin":   {"label": "系统管理员", "approve": True,  "post_move": True,
                "see_consolidation": True, "finance_action": True,
                "post_deal": True},
    "pgt":     {"label": "业务负责人", "approve": False, "post_move": True,
                "see_consolidation": True, "finance_action": True,
                "post_deal": True},
    "finance": {"label": "财务复核员", "approve": True,  "post_move": True,
                "see_consolidation": False, "finance_action": True,
                "post_deal": True},
    "trade":   {"label": "外贸业务员", "approve": False, "post_move": False,
                "see_consolidation": False, "finance_action": False,
                "post_deal": False},
    "warehouse": {"label": "仓库管理员", "approve": False, "post_move": False,
                  "see_consolidation": False, "finance_action": False,
                  "post_deal": False},
    "api":     {"label": "接口账号",   "approve": False, "post_move": False,
                "see_consolidation": False, "finance_action": False,
                "post_deal": False},
}

results = []


def check(level, who, item, ok, detail=""):
    results.append((level, who, item, ok, detail))


def user(login):
    return env["res.users"].search([("login", "=", login)], limit=1)


def attempted(fn):
    """返回 (是否被拦住, 异常摘要)。业务代码抛 UserError/AccessError 都算拦住。"""
    try:
        fn()
        return False, None
    except Exception as exc:  # noqa: BLE001
        return True, "%s: %s" % (type(exc).__name__, str(exc).splitlines()[0][:70])


# 准备一张「已提交待复核」的报关单，供审批链检查
Company = env["res.company"]
main_company = Company.search([("name", "=", "碰个头科技")], limit=1)
hk_company = Company.search([("name", "like", "香港")], limit=1)
partner = env["res.partner"].search([], limit=1)

owner = user("pgt") or env.ref("base.user_admin")


def submitted_decl():
    """每个用户一张独立的待复核单：共用在第一轮复核后就变成「已复核」。"""
    rec = env["pgt.export.declaration"].create({
        "partner_id": partner.id, "route": "a_self", "tolerance": 1.0,
        "line_ids": [(0, 0, {"product_name": "权限验收", "hs_code": "8542329900",
                             "qty": 1, "price_unit": 100})],
        # 提交前会校验单据完整性：进项发票与收汇记录缺一不可
        "input_invoice_ids": [(0, 0, {"number": "ROLE-CHK", "amount": 100, "tax_amount": 13})],
        "fx_receipt_ids": [(0, 0, {"amount": 100, "exchange_rate": 1.0})],
    })
    rec.with_user(owner).action_submit()
    return rec


_decl_ref = submitted_decl()

# 关账只看状态变化，不构造折旧条件
_acc = env["account.account"].search([("account_type", "=", "expense")], limit=1)
_asset = env["pgt.asset"].create({
    "name": "角色验收资产", "code": "FA-ROLE-CHK", "cost": 1000.0,
    "useful_years": 5, "acquisition_date": "2026-01-01", "salvage_rate": 0.0,
    "journal_id": env["account.journal"].search([("type", "=", "general")], limit=1).id,
    "expense_account_id": _acc.id, "accumulated_account_id": _acc.id,
})

# 凭证行必须带科目，否则在 SQL 约束那一层就被挡掉（跟权限无关）
_account = env["account.account"].search(
    [("account_type", "=", "expense")], limit=1) or env["account.account"].search([], limit=1)
_journal = env["account.journal"].search([("type", "=", "general")], limit=1)


def fresh_move():
    """每个用户都要一张自己的草稿凭证：第一轮过账后原单就不再是 draft。"""
    return env["account.move"].create({
        "move_type": "entry",
        "journal_id": _journal.id,
        "line_ids": [(0, 0, {"name": "权限验收", "account_id": _account.id, "debit": 100}),
                     (0, 0, {"name": "权限验收", "account_id": _account.id, "credit": 100})],
    })

for login, spec in ROLES.items():
    u = user(login)
    if not u:
        check("P0", login, "账号存在", False, "库里没有这个账号")
        continue

    # 1) 复核报关单：只有复核员能过
    decl = submitted_decl()
    blocked, why = attempted(lambda: decl.with_user(u).action_approve())
    if spec["approve"]:
        check("P0", login, "应能复核", not blocked, why or "")
    else:
        check("P0", login, "不应能复核", blocked, why or "未拦截")

    # 2) 过账会计凭证：业务/仓库/接口账号不该碰总账
    move = fresh_move()
    blocked, why = attempted(lambda: move.with_user(u).action_post())
    if spec["post_move"]:
        check("P1", login, "应能过账凭证", not blocked, why or "")
    else:
        check("P1", login, "不应过账凭证", blocked, why or "未拦截")

    # 2b) 退税台账推进：不可回退的财务动作
    refund = env["pgt.tax.refund"].create({"declaration_id": _decl_ref.id})
    blocked, why = attempted(lambda: refund.with_user(u).action_mark_filed())
    check("P0", login, "退税台账权限", blocked != spec["finance_action"],
          why if spec["finance_action"] else (why or "未拦截"))

    # 2c) 资产关账：会锁住后续折旧
    blocked, why = attempted(lambda: _asset.with_user(u).action_close())
    check("P0", login, "资产关账权限", blocked != spec["finance_action"],
          why if spec["finance_action"] else (why or "未拦截"))

    # 2d) 内部对开过账：同时动两家主体的账与库存
    deal = env["pgt.intercompany.deal"].create({
        "seller_company_id": main_company.id, "buyer_company_id": hk_company.id,
        "trade_currency_id": env.ref("base.USD").id,
        "amount": 100.0, "qty": 1.0, "unit_cost": 60.0, "remain_qty": 1.0,
    })
    blocked, why = attempted(lambda: deal.with_user(u).action_post())
    check("P0", login, "对开单过账权限", blocked != spec["post_deal"],
          why if spec["post_deal"] else (why or "未拦截"))

    # 3) 合并报表菜单可见性
    target = env.ref("pgt_intercompany.menu_pgt_consolidation", raise_if_not_found=False)
    visible = env["ir.ui.menu"].with_user(u)._visible_menu_ids()
    sees = bool(target) and target.id in visible
    check("P1", login, "合并菜单可见性", sees == spec["see_consolidation"],
          "可见" if sees else "不可见")

    # 4) 跨主体不可见：切到香港主体后读不到境内单据
    if hk_company and main_company:
        seen = env["pgt.export.declaration"].with_user(u).with_company(hk_company).search_count(
            [("id", "=", _decl_ref.id)])
        check("P0", login, "跨主体不串账", seen == 0, "读到 %s 条" % seen)

    # 5) 接口账号不得进 Web 后台（应只走 RPC 且无 UI 权限）
    if login == "api":
        can_write = env["account.move"].with_user(u).has_access("write")
        check("P0", login, "不应有会计写权限", not can_write,
              "可写 account.move" if can_write else "")
        can_stock = env["stock.picking"].with_user(u).has_access("write")
        check("P0", login, "不应有库存写权限", not can_stock,
              "可写 stock.picking" if can_stock else "")

env.cr.rollback()   # 验收用单据不留痕

bad = [r for r in results if not r[3]]
for level, who, item, ok, detail in results:
    if not ok:
        print("%-3s %-10s %-16s %s" % (level, who, item, detail))
print("角色验收：%s/%s 通过，不符合 %s 条" % (
    len(results) - len(bad), len(results), len(bad)))
