"""最小账号集测试：用真实调用判断「最少几个账号才不出现自录自审与单点」。

判据两条，都靠实际调用得出，不读组配置：
    自录自审 = 同一账号既能建单、又能复核这张单
    单点      = 某项能力只有一个账号具备

跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/min_accounts_test.py
"""

LOGINS = ["admin", "pgt", "finance", "trade", "warehouse", "api"]
partner = env["res.partner"].search([], limit=1)


def can(login, check):
    user = env["res.users"].search([("login", "=", login)], limit=1)
    if not user:
        return None
    try:
        check(user)
        return True
    except Exception:  # noqa: BLE001
        return False


def make_declaration(user):
    rec = env["pgt.export.declaration"].with_user(user).create({
        "partner_id": partner.id, "route": "a_self", "tolerance": 1.0,
        "line_ids": [(0, 0, {"product_name": "最小集测试", "hs_code": "8542329900",
                             "qty": 1, "price_unit": 100})],
        "input_invoice_ids": [(0, 0, {"number": "MIN-1", "amount": 100, "tax_amount": 13})],
        "fx_receipt_ids": [(0, 0, {"amount": 100, "exchange_rate": 1.0})],
    })
    return rec


def check_self_approve(login):
    """同一账号建单 + 提交 + 复核，全通即为自录自审。"""
    user = env["res.users"].search([("login", "=", login)], limit=1)
    rec = make_declaration(user)
    rec.with_user(user).action_submit()
    rec.with_user(user).action_approve()
    return True


def check_entry(login):
    user = env["res.users"].search([("login", "=", login)], limit=1)
    make_declaration(user)
    return True


def check_approve_only(login):
    user = env["res.users"].search([("login", "=", login)], limit=1)
    rec = make_declaration(env.ref("base.user_admin"))
    rec.with_user(env.ref("base.user_admin")).action_submit()
    rec.with_user(user).action_approve()
    return True


def check_stock(login):
    user = env["res.users"].search([("login", "=", login)], limit=1)
    env["stock.picking"].with_user(user).create({
        "picking_type_id": env["stock.picking.type"].search(
            [("code", "=", "internal")], limit=1).id,
        "location_id": env["stock.warehouse"].search([], limit=1).lot_stock_id.id,
        "location_dest_id": env["stock.warehouse"].search([], limit=1).lot_stock_id.id,
    })
    return True


def check_consolidation(login):
    user = env["res.users"].search([("login", "=", login)], limit=1)
    run = env["pgt.consolidation.run"].with_user(user).create({
        "date_from": "2026-01-01", "date_to": "2026-12-31",
        "company_ids": [(6, 0, env["res.company"].search([]).ids)],
    })
    run.with_user(user).action_compute()
    return True


def check_close_asset(login):
    user = env["res.users"].search([("login", "=", login)], limit=1)
    acc = env["account.account"].search([("account_type", "=", "expense")], limit=1)
    asset = env["pgt.asset"].create({
        "name": "最小集资产", "code": "FA-MIN", "cost": 1000.0,
        "useful_years": 5, "acquisition_date": "2026-01-01", "salvage_rate": 0.0,
        "journal_id": env["account.journal"].search([("type", "=", "general")], limit=1).id,
        "expense_account_id": acc.id, "accumulated_account_id": acc.id,
    })
    asset.with_user(user).action_close()
    return True


CAPS = [
    ("报关单录入", check_entry),
    ("报关单复核", check_approve_only),
    ("自录自审（应全为否）", check_self_approve),
    ("库存作业", check_stock),
    ("集团合并", check_consolidation),
    ("资产关账", check_close_asset),
]

print("%-22s %s" % ("能力", " ".join("%-9s" % l for l in LOGINS)))
matrix = {}
for label, fn in CAPS:
    row = {}
    for login in LOGINS:
        try:
            row[login] = fn(login)
        except Exception:  # noqa: BLE001
            row[login] = False
        env.cr.rollback()          # 每次只测一条，不留数据
    matrix[label] = row
    print("%-22s %s" % (label, " ".join("%-9s" % ("可" if row[l] else "—") for l in LOGINS)))

self_approvers = [l for l in LOGINS if matrix["自录自审（应全为否）"][l]]
print("\n能自录自审的账号：", ", ".join(self_approvers) or "无")

for label in ("集团合并", "资产关账"):
    owners = [l for l in LOGINS if matrix[label][l]]
    print("%s 可执行账号：%s%s" % (label, ", ".join(owners) or "无",
                                   "（单点）" if len(owners) == 1 else ""))
env.cr.rollback()
