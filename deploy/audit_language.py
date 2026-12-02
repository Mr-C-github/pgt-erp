"""中文化体检：找出「界面上还能看到英文」的数据层记录。

Odoo 的翻译存在字段的 jsonb 里（`{"en_US": "...", "zh_CN": "..."}`），
所以可以直接查「有 en_US 但没有 zh_CN」的记录——这就是用户会看到英文的地方。
纯代码里的英文（按钮、字段标签）走 .po，不在这里管。

跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/audit_language.py
"""

# 用户真正看得见名字的模型；技术表（视图、字段定义）不列
WATCH = [
    ("ir.ui.menu", "name", "菜单"),
    ("ir.actions.act_window", "name", "窗口动作"),
    ("res.groups", "name", "权限组"),
    ("stock.warehouse", "name", "仓库"),
    ("stock.picking.type", "name", "作业类型"),
    ("stock.location", "name", "库位"),
    ("uom.uom", "name", "计量单位"),
    ("account.journal", "name", "日记账"),
    ("account.account", "name", "会计科目"),
    ("account.tax", "name", "税"),
    ("mail.activity.type", "name", "活动类型"),
    ("discuss.channel", "name", "讨论频道"),
    ("ir.cron", "name", "定时任务"),
    ("res.currency", "name", "币种"),
]

rows = []
for model, fname, label in WATCH:
    if model not in env:
        continue
    Model = env[model].with_context(active_test=False)
    table = Model._table
    column = Model._fields[fname].column_name if hasattr(Model._fields[fname], "column_name") else fname
    env.cr.execute(
        """SELECT data_type FROM information_schema.columns
           WHERE table_name = %s AND column_name = %s""", (table, column))
    kind = env.cr.fetchone()
    if not kind or kind[0] not in ("jsonb",):
        continue          # varchar 字段不可翻译，翻译文件里也没有它的份
    # 只有含英文字母的值才算「用户会看到英文」；"13%" 这类数字税率两边写法一样
    env.cr.execute(
        """SELECT count(*) FROM %s
           WHERE %s ? 'en_US' AND NOT (%s ? 'zh_CN')
             AND %s->>'en_US' ~ '[A-Za-z]{2,}'""" % (table, column, column, column))
    missing = env.cr.fetchone()[0]
    if not missing:
        continue
    env.cr.execute(
        """SELECT %s->>'en_US' FROM %s
           WHERE %s ? 'en_US' AND NOT (%s ? 'zh_CN')
             AND %s->>'en_US' ~ '[A-Za-z]{2,}'
           ORDER BY id LIMIT 3""" % (column, table, column, column, column))
    samples = [r[0] for r in env.cr.fetchall()]
    rows.append((label, model, missing, samples))

total = sum(r[2] for r in rows)
for label, model, missing, samples in rows:
    print("%-8s %-26s %4s 条缺中文｜例：%s" % (
        label, model, missing, "、".join(s for s in samples if s)[:56]))
print("合计 %s 条记录缺中文（%s 类）" % (total, len(rows)))
