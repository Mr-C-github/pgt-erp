"""角色最小权限对齐（可重复执行）。

只解决一件事：业务负责人账号不应带 base.group_system（系统设置权）。
实测：pgt 账号同时具备会计管理员与系统设置权，而「系统设置权」会让人绕过
业务层的所有约束——审批链拦的是没有复核员组的用户，系统管理员是应急豁免。

口径：
    会计管理员 = 能做账、能配置科目与税率
    系统设置权 = 能改字段、装模块、看技术视图 —— 这是 IT 的事，不是财务的事

跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/setup_role_matrix.py
"""

REMOVE = {
    "pgt": ["base.group_system"],
}

REQUIRE = {
    "pgt": ["account.group_account_manager", "stock.group_stock_manager",
            "pgt_trade.group_trade_manager"],
    "finance": ["pgt_trade.group_approver", "account.group_account_invoice"],
    "trade": ["pgt_trade.group_declaration_user"],
    "warehouse": ["stock.group_stock_user"],
}

# 明确不该有的组：给了就等于让「录入」与「复核」落在同一个人身上
FORBID = {
    "finance": ["pgt_trade.group_declaration_user", "pgt_trade.group_trade_manager"],
    "warehouse": ["pgt_trade.group_declaration_user", "pgt_trade.group_trade_manager"],
    "trade": ["pgt_trade.group_approver"],
}


def get_user(login):
    return env["res.users"].with_context(active_test=False).search([("login", "=", login)], limit=1)


changed = 0

for login, xmlids in REMOVE.items():
    u = get_user(login)
    if not u:
        print("SKIP %s 账号不存在" % login)
        continue
    drop = env["res.groups"]
    for xid in xmlids:
        g = env.ref(xid, raise_if_not_found=False)
        if g and g in u.all_group_ids:
            drop |= g
    if drop:
        u.write({"group_ids": [(3, g.id) for g in drop]})
        print("OK   %s 收回 %s" % (login, ", ".join(drop.mapped("full_name"))))
        changed += 1
    else:
        print("SKIP %s 已是目标状态" % login)

for login, xmlids in REQUIRE.items():
    u = get_user(login)
    if not u:
        print("SKIP %s 账号不存在" % login)
        continue
    add = env["res.groups"]
    for xid in xmlids:
        g = env.ref(xid, raise_if_not_found=False)
        if g and g not in u.all_group_ids:
            add |= g
    if add:
        u.write({"group_ids": [(4, g.id) for g in add]})
        print("OK   %s 补上 %s" % (login, ", ".join(add.mapped("full_name"))))
        changed += 1
    else:
        print("SKIP %s 已具备所需组" % login)

for login, xmlids in FORBID.items():
    u = get_user(login)
    if not u:
        continue
    drop = env["res.groups"]
    for xid in xmlids:
        g = env.ref(xid, raise_if_not_found=False)
        if g and g in u.all_group_ids:
            drop |= g
    if drop:
        u.write({"group_ids": [(3, g.id) for g in drop]})
        print("OK   %s 收回 %s（避免自录自审）" % (
            login, ", ".join(drop.mapped("name"))))
        changed += 1

if changed:
    env.cr.commit()
print("角色矩阵：改动 %s 处" % changed)
