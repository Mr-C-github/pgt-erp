"""卸载通行密钥（passkey）登录。

口径：auth.passkey.key 一直是 0 条 —— 没有任何员工注册过密钥，登录页那个按钮
点下去只会弹一下系统窗口再无声返回。小团队改用密码登录更省事。

为什么卸载就够、不用再改 `auto_install`：
`ir.module.module.button_install` 只会把「至少一个依赖处于 to install」的
auto_install 模块带进来（见 odoo/addons/base/models/ir_module.py 中
`must_install`）。auth_passkey 的依赖（web / auth_signup）在本库里都是已安装，
所以升级、装别的模块都不会把它带回来；实测 `-u base` 之后状态仍是 uninstalled。
另外 auto_install 这个字段每次刷新模块列表都会被 manifest 覆盖，写 DB 也留不住，
所以这里不做无用的封堵。

跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/uninstall_passkey.py
"""

TARGETS = ["auth_passkey_portal", "auth_passkey"]

M = env["ir.module.module"]

# 被依赖的先卸（portal 依赖 auth_passkey）
for name in TARGETS:
    mod = M.search([("name", "=", name)], limit=1)
    if not mod:
        print("SKIP %-22s 不存在" % name)
    elif mod.state == "installed":
        mod.button_immediate_uninstall()
        print("OK   卸载 %s" % name)
    else:
        print("SKIP %-22s 已是 %s" % (name, mod.state))

env.cr.commit()

for name in TARGETS:
    mod = M.search([("name", "=", name)], limit=1)
    if mod:
        rev = M.search([("state", "=", "installed")]).filtered(
            lambda x: mod in x.dependencies_id.mapped("depend_id"))
        print("%-22s 反向依赖：%s" % (name, ", ".join(rev.mapped("name")) or "无"))

print("仍装着：", ", ".join(M.search([
    ("state", "=", "installed"), ("name", "in", TARGETS)]).mapped("name")) or "无")
print("已注册密钥：", env["auth.passkey.key"].search_count([])
      if "auth.passkey.key" in env else "模型已移除")
