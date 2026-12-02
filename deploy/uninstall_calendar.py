"""卸载日历（团队日程）及其附属，并确认没有业务模块被牵连。

口径：本系统是贸易 ERP，会议排期走钉钉/飞书；Odoo 里 calendar.event 一直是 0 条。
`utm`（链接追踪）不能删——sale 依赖它；只摘菜单，见 data/ui_trim.xml。

跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/uninstall_calendar.py
"""

TARGETS = ["calendar"]

M = env["ir.module.module"]
installed = M.search([("state", "=", "installed")])

# 先算「只被这些目标依赖」的附属模块，一起卸；被其他模块需要的不能动
closure, frontier = set(), set()
for name in TARGETS:
    mod = M.search([("name", "=", name)], limit=1)
    if mod and mod.state == "installed":
        frontier.add(mod.id)
        closure.add(mod.id)

while frontier:
    dependents = M.search([
        ("state", "=", "installed"),
        ("dependencies_id.depend_id", "in", list(frontier)),
    ])
    new = set(dependents.ids) - closure
    # 只有「除目标链以外没人依赖」的才进闭包
    closure |= new
    frontier = new

mods = M.browse(sorted(closure))

# 安全闸：闭包外如果有已装模块依赖闭包内的模块，卸载会牵连它们
external = M.search([
    ("state", "=", "installed"),
    ("id", "not in", list(closure)),
    ("dependencies_id.depend_id", "in", list(closure)),
])
if external:
    print("中止：以下保留模块依赖待卸模块 —— %s" % ", ".join(external.mapped("name")))
else:
    print("待卸载 %s 个：%s" % (len(mods), ", ".join(mods.mapped("name"))))
    for mod in sorted(mods, key=lambda m: len(m.dependencies_id)):
        try:
            mod.button_immediate_uninstall()
            print("OK   %s" % mod.name)
        except Exception as exc:  # noqa: BLE001
            print("失败 %-22s %s" % (mod.name, str(exc).splitlines()[0][:70]))
    env.cr.commit()

left = M.search([("state", "=", "installed"), ("name", "in", TARGETS)]).mapped("name")
print("仍装着：", ", ".join(left) or "无")
print("日历事件剩余：", env["calendar.event"].search_count([]) if "calendar.event" in env else "模型已移除")
