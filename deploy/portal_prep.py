"""门户冒烟的前置数据：建两个客户各一张报关单 + 门户账号，输出所需变量。

供 deploy/portal-smoke.sh 调用，输出 KEY=VALUE 行，便于 shell eval。
"""

import odoo  # noqa: F401  保证 odoo 包可导入

pa = env["res.partner"].search([("name", "=", "冒烟客户 A")], limit=1) or env["res.partner"].create(
    {"name": "冒烟客户 A", "is_company": True})
pb = env["res.partner"].search([("name", "=", "冒烟客户 B")], limit=1) or env["res.partner"].create(
    {"name": "冒烟客户 B", "is_company": True})

env["pgt.tax.rate"].search([("code", "=", "8542320090")]) or env["pgt.tax.rate"].create(
    {"code": "8542320090", "name": "集成电路", "rate": 13.0, "date_from": "2026-01-01"})


def _declaration(partner):
    decl = env["pgt.export.declaration"].search([("partner_id", "=", partner.id)], limit=1)
    if not decl:
        decl = env["pgt.export.declaration"].create({
            "partner_id": partner.id, "route": "a_self", "tolerance": 1.0,
            "line_ids": [(0, 0, {"product_name": "MCU", "hs_code": "8542320090",
                                 "qty": 1, "price_unit": 800.0})],
        })
    return decl


da, db = _declaration(pa), _declaration(pb)

user = env["res.users"].search([("login", "=", "portal_a")], limit=1)
if not user:
    env["res.users"].create({
        "name": "门户冒烟 A", "login": "portal_a", "password": "Portal@2026",
        "partner_id": pa.id,
        "group_ids": [(6, 0, [env.ref("base.group_portal").id])],
    })
token = da._portal_ensure_token()
env.cr.commit()

print("OWN_ID=%s" % da.id)
print("OTHER_ID=%s" % db.id)
print("TOKEN=%s" % token)
