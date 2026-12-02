"""卸载与贸易业务无关的模块：制造 / 项目 / 维护 / CRM。

为什么要固定成脚本：卸载会产生级联（30 个桥接模块），
顺序错了会出现「父模块被删、桥接还指着它」。这里按依赖数从少到多卸。

跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/uninstall_unused.py
"""

TARGETS = ["mrp", "project", "maintenance", "crm"]

M = env["ir.module.module"]
installed = M.search([("state", "=", "installed")])

closure, frontier = set(), set()
for name in TARGETS:
    mod = M.search([("name", "=", name)], limit=1)
    if mod:
        frontier.add(mod.id)
        closure.add(mod.id)
while frontier:
    deps = M.search([("state", "=", "installed"),
                     ("dependencies_id.depend_id", "in", list(frontier))])
    new = set(deps.ids) - closure
    closure |= new
    frontier = new

mods = M.browse(sorted(closure))
print("待卸载 %s 个模块" % len(mods))

failed = []
for mod in sorted(mods, key=lambda m: len(m.dependencies_id)):
    try:
        mod.button_immediate_uninstall()
    except Exception as exc:  # noqa: BLE001
        failed.append((mod.name, str(exc).splitlines()[0][:70]))
        print("失败 %-24s %s" % (mod.name, failed[-1][1]))

env.cr.commit()
left = M.search([("state", "=", "installed"), ("name", "in", TARGETS)]).mapped("name")
print("仍装着:", ", ".join(left) or "无")
print("剩余已装模块数:", M.search_count([("state", "=", "installed")]))
