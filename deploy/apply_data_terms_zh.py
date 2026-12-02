"""把数据层的英文名称补上 zh_CN 译文（科目 / 作业类型 / 权限组）。

为什么需要单独做：这些记录是运行时创建的（建仓库时自动生成作业类型、
装会计模板时生成科目），没有 xmlid，.po 里的译文匹配不到它们，
所以 `--load-language=zh_CN` 跑完它们照样是英文。

译文来源：`docs/scripts/erp_data_terms_zh.py` 用本地模型批量生成，
下面 OVERRIDES 里是主模型改过口径的少数几条（香港口径 / 财务术语）。

跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/apply_data_terms_zh.py
"""

import json

TERMS_FILE = "/tmp/zh_terms.json"

# 本地模型译错、按香港/内地会计口径修正的几条
OVERRIDES = {
    "MPF Accrued (Employer)": "应付强积金（雇主）",
    "MPF Witheld (Employee)": "应付强积金（雇员代扣）",
    "MPF Contribution (Employer)": "强积金供款（雇主）",
    "Rent & Rates": "租金及差饷",
    "Provision for Taxation": "税项准备",
    "Profit & Loss Account": "损益汇总科目",
}

# mrp 已卸载，但它建过的作业类型还留在仓库配置里，点开是空功能
DEAD_PICKING_TYPES = ("Manufacturing", "Pick Components", "Store Finished Product")

try:
    payload = json.load(open(TERMS_FILE, encoding="utf-8"))
except OSError:
    raise SystemExit("找不到 %s：先跑 docs/scripts/erp_data_terms_zh.py" % TERMS_FILE)

translations = payload.get("translations") or []
applied, skipped = 0, 0

for item in translations:
    model_name, rec_id = item["model"], item["id"]
    zh = OVERRIDES.get(item["en"], item["zh"])
    if not zh:
        skipped += 1
        continue
    record = env[model_name].with_context(active_test=False).browse(rec_id)
    if not record.exists():
        skipped += 1
        continue
    # 只写指定语言的译文，不动 en_US 原名
    record.with_context(lang="zh_CN").write({"name": zh})
    applied += 1

# mrp 已卸载，它建过的作业类型还挂在仓库配置里，点开是空功能。
# 不能删：stock_rule 有外键指过来（路由规则还留着），删会直接触发
# ForeignKeyViolation。停用即可——菜单不再出现，历史单据也不受影响。
dead = env["stock.picking.type"].with_context(
    active_test=False, lang="en_US").search(
    [("name", "in", list(DEAD_PICKING_TYPES))])
removable = dead.filtered(lambda p: not env["stock.picking"].with_context(
    active_test=False).search_count([("picking_type_id", "=", p.id)]))
kept = dead - removable
if removable:
    removable.write({"active": False})

# 我们自建的菜单/动作/权限组名称本身就是中文，只是存在 en_US 键里。
# 补一份 zh_CN 同名值：不然英文用户会看到中文、翻译导出也会把它们当英文源。
import re
CJK = re.compile(r"[\u4e00-\u9fff]")
copied = 0
for model_name in ("ir.ui.menu", "ir.actions.act_window", "res.groups",
                   "account.tax", "stock.picking.type", "account.account"):
    Model = env[model_name].with_context(active_test=False)
    table, column = Model._table, "name"
    env.cr.execute(
        """SELECT id, %s->>'en_US' FROM %s
           WHERE %s ? 'en_US' AND NOT (%s ? 'zh_CN')""" % (column, table, column, column))
    for rec_id, en in env.cr.fetchall():
        if not en:
            continue
        if CJK.search(en) or en.replace("%", "").replace(".", "").isdigit():
            Model.browse(rec_id).with_context(lang="zh_CN").write({"name": en})
            copied += 1

env.cr.commit()
print("自建中文名补 zh_CN 键 %s 条" % copied)
print("译文写入 %s 条（跳过 %s），口径修正 %s 条" % (
    applied, skipped, sum(1 for t in translations if t["en"] in OVERRIDES)))
print("停用 mrp 遗留作业类型 %s 个" % len(removable))
if kept:
    print("保留 %s 个（已有单据引用）：%s" % (len(kept), ", ".join(kept.mapped("name"))))
