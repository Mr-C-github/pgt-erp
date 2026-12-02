"""功能闭环静态审计：找出「看起来有、实际点不动」的地方。

不靠人肉点菜单，而是把四类常见断链一次查完：
1. 模型有表无权限 → 菜单进去报 AccessError
2. 视图里 button 指向不存在的方法 → 点下去 AttributeError
3. 自研模型缺 company_id → 多主体下串账
4. 报表动作指向不存在的 report → 打印时 500

跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/audit-closure.py
"""

import re

findings = []


def add(level, kind, detail):
    findings.append((level, kind, detail))


# 1. 自研模型的权限覆盖
models = env["ir.model"].search([("model", "like", "pgt.%")])
# 抽象混入没有表，也就没有权限可配，不算断链
ABSTRACT = ("pgt.audit.mixin", "pgt.role.guard")
models = models.filtered(lambda m: m.model not in ABSTRACT)
for model in models:
    rules = env["ir.model.access"].search([("model_id", "=", model.id)])
    if not rules:
        add("P0", "无权限规则", model.model)

# 2. 视图里的 object 按钮必须对应真实方法
checked = 0
broken_buttons = []
views = env["ir.ui.view"].search([("model", "like", "pgt.%%")])
for view in views:
    arch = view.arch_db or ""
    if not arch:
        continue
    for name in re.findall(r'<button[^>]*\bname="([^"]+)"[^>]*\btype="object"', arch):
        checked += 1
        model = env.get(view.model or "")
        if model is None or not hasattr(model, name):
            broken_buttons.append("%s.%s" % (view.model, name))
if broken_buttons:
    add("P0", "按钮无方法", ", ".join(sorted(set(broken_buttons))[:5]))

# 3. 自研模型缺 company_id（多主体下会串账）
# 明确不按主体隔离的模型，附原因；不写原因的就算断链
COMPANY_EXEMPT = {
    "pgt.audit.log": "日志本身记录 company_id，不参与隔离",
    "pgt.consolidation.run": "跨主体测算，范围由 company_ids 决定",
    "pgt.consolidation.line": "合并明细行，跟随测算",
    "pgt.declaration.import": "瞬向导",
    "pgt.opening.import": "瞬向导",
    "pgt.customs.import": "瞬向导",
    "pgt.bank.import": "瞬向导",
    "pgt.fx.rate.import": "瞬向导",
    "pgt.tax.rate": "全局退税率参考表，全主体共用",
    "pgt.product.alternative": "产品主数据，全主体共用",
    "pgt.declaration.line": "报关单明细行，跟随主表",
    "pgt.iqc.line": "检验明细行，跟随检验单",
    "pgt.iqc.item": "检验项目行，跟随检验单",
    "pgt.asset.depreciation": "折旧行，跟随资产卡片",
    "pgt.intercompany.deal.line": "对开单货物明细，跟随对开单",
}
no_company = []
for model in models:
    if model.model in COMPANY_EXEMPT:
        continue
    Model = env.get(model.model)
    if Model is not None and "company_id" not in Model._fields:
        no_company.append(model.model)
if no_company:
    add("P1", "缺 company_id", ", ".join(no_company[:6]))

# 3b. 应急通道是否成立：系统管理员必须能维护业务数据。
# 实测踩到：pgt.asset 只给 account.group_account_user 写权限，管理员点关账直接被 ACL 拦，
# 「管理员可应急」就成了一句空话。
admin = env.ref("base.user_admin")
for model in models:
    if model.model in ("pgt.audit.log",):    # 审计日志按设计只读，谁都不能改
        continue
    Model = env.get(model.model)
    if Model is None:
        continue
    if not Model.with_user(admin).has_access("write"):
        add("P0", "管理员不可写", model.model)

# 4. 报表动作能否解析
for report in env["ir.actions.report"].search([("model", "like", "pgt.%")]):
    try:
        report._get_reports([], "pdf")
    except Exception as exc:  # noqa: BLE001
        add("P0", "报表不可用", "%s: %s" % (report.name, type(exc).__name__))

# 5. 菜单死角：只查自研模块，Odoo 核心自带 14 个空壳菜单不归我们管
OWN_MENU_ROOTS = ("芯片贸易", "集团合并", "单证与本地化")
for menu in env["ir.ui.menu"].search([("action", "=", False)]):
    if not any(root in (menu.complete_name or "") for root in OWN_MENU_ROOTS):
        continue
    if not env["ir.ui.menu"].search_count([("parent_id", "=", menu.id)]):
        add("P1", "菜单死角", menu.complete_name)

# 6. 视图能否渲染（只查 form/list/search 首屏）
for model in models:
    Model = env.get(model.model)
    if Model is None:
        continue
    for view_type in ("list", "form"):
        try:
            Model.get_view(view_type=view_type)
        except Exception as exc:  # noqa: BLE001
            add("P0", "视图打不开", "%s %s: %s" % (model.model, view_type,
                                                  type(exc).__name__))

print("审计项：模型 %s / 按钮 %s 个" % (len(models), checked))
if not findings:
    print("结论：未发现断链")
for level, kind, detail in findings[:14]:
    print("%-3s %-12s %s" % (level, kind, detail))
print("共 %s 条（P0 %s / P1 %s）" % (
    len(findings),
    sum(1 for f in findings if f[0] == "P0"),
    sum(1 for f in findings if f[0] == "P1")))
