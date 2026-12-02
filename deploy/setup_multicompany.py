"""多主体 / 多仓结构：境内主体 + 香港离岸主体 + 保税仓。

幂等：重复跑只补缺，不重复建。跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/setup_multicompany.py
"""

COMPANIES = [
    # name, currency_xmlid, 仓库名, 仓库代码, 是否保税
    ("碰个头科技（香港）", "base.HKD", "香港中转仓", "HK", False),
]

BONDED_WAREHOUSE = ("保税仓", "BND")

main = env.company if env.company.name != "碰个头科技" else env["res.company"].search(
    [("name", "=", "碰个头科技")], limit=1)
if not main:
    raise SystemExit("找不到境内主体「碰个头科技」，先建主体再跑本脚本")

created = []
for name, currency_xmlid, wh_name, wh_code, is_bonded in COMPANIES:
    company = env["res.company"].search([("name", "=", name)], limit=1)
    if not company:
        company = env["res.company"].create({
            "name": name,
            "currency_id": env.ref(currency_xmlid).id,
        })
        created.append(name)
    warehouse = env["stock.warehouse"].search([("company_id", "=", company.id)], limit=1)
    if not warehouse:
        env["stock.warehouse"].create({"name": wh_name, "code": wh_code, "company_id": company.id})

# 保税仓挂在境内主体下：货物未清关，法律上仍在保税监管区，账套跟境内
bonded_name, bonded_code = BONDED_WAREHOUSE
bonded_wh = env["stock.warehouse"].search([("code", "=", bonded_code)], limit=1)
if not bonded_wh:
    env["stock.warehouse"].create({
        "name": bonded_name, "code": bonded_code, "company_id": main.id,
    })

# 内部用户要能切主体：把新主体加进已有用户的允许公司列表
for user in env["res.users"].search([("share", "=", False)]):
    missing = env["res.company"].search([("id", "not in", user.company_ids.ids)])
    if missing:
        user.write({"company_ids": [(4, c.id) for c in missing]})
env.cr.commit()

print("新增主体：%s" % (", ".join(created) or "无（已存在）"))
for company in env["res.company"].search([]):
    whs = env["stock.warehouse"].search([("company_id", "=", company.id)])
    print("  %s | %s | 仓库 %s" % (company.name, company.currency_id.name,
                                 ", ".join(whs.mapped("code")) or "-"))

# 隔离校验：在 A 公司上下文里数不到 B 公司的单证
hk = env["res.company"].search([("name", "like", "香港")], limit=1)
if hk:
    # shell 默认 uid=1（超级用户）会绕过所有规则，这里必须换普通管理员来验
    admin = env.ref("base.user_admin")
    admin.write({"company_ids": [(4, c.id) for c in env["res.company"].search([])]})
    a_count = env["pgt.export.declaration"].with_user(admin).with_company(main).search_count([])
    b_count = env["pgt.export.declaration"].with_user(admin).with_company(hk).search_count([])
    print("隔离校验：境内可见 %s 单，香港可见 %s 单（应为 0）" % (a_count, b_count))
