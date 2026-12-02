"""精简 HR 附属模块：只留「员工档案 + 费用报销」，去掉考勤/技能/组织架构/远程办公。

为什么保留 hr 与 hr_expense：
    报关费（T05）走的就是 hr_expense，库里有单据 `报关费-2026-06` 1200 元（approved）。
    hr_expense 依赖 hr，删 hr 会连带删掉报销能力，报关费只能回到供应商账单手工录。

为什么删其余：
    hr_holidays / hr_homeworking / hr_skills / hr_org_chart 全是 0 条业务数据，
    考勤与请假按计划走钉钉/飞书，留在 Odoo 里只会让菜单变长。

跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/trim_hr.py
"""

DROP = [
    "hr_holidays",
    "hr_holidays_homeworking",
    "hr_homeworking",
    "hr_homeworking_calendar",
    "hr_skills",
    "hr_org_chart",
]

M = env["ir.module.module"]

# 任何被「不在删除名单里」的已装模块依赖的对象都不能删，否则会牵连
# hr_expense 这类还要用的模块。
keep = set(M.search([("state", "=", "installed"), ("name", "not in", DROP)]).ids)
blocked = []
for name in DROP:
    mod = M.search([("name", "=", name)], limit=1)
    if not mod or mod.state != "installed":
        continue
    dependents = M.search([
        ("state", "=", "installed"),
        ("dependencies_id.depend_id", "=", mod.id),
    ])
    outsiders = dependents.filtered(lambda m: m.id not in keep - set([mod.id]))
    # 只关心「留下不删」的模块是否依赖它
    still_needed = [m.name for m in dependents if m.name not in DROP]
    if still_needed:
        blocked.append((name, still_needed))

if blocked:
    for name, needers in blocked:
        print("跳过 %-26s 被这些保留模块依赖：%s" % (name, ", ".join(needers)))
else:
    print("依赖检查通过，可全部卸载")

for name in DROP:
    mod = M.search([("name", "=", name)], limit=1)
    if not mod or mod.state != "installed":
        print("跳过 %-26s 未安装" % name)
        continue
    if any(b[0] == name for b in blocked):
        continue
    try:
        mod.button_immediate_uninstall()
        print("OK   %s 已卸载" % name)
    except Exception as exc:  # noqa: BLE001
        print("失败 %-26s %s" % (name, str(exc).splitlines()[0][:70]))

env.cr.commit()
print("HR 剩余：", ", ".join(
    M.search([("state", "=", "installed"), ("name", "like", "hr")]).mapped("name")))
print("费用单据仍在：", env["hr.expense"].search_count([]), "条")
