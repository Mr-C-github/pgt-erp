"""给香港主体加载科目表（HK 本地化）。

Odoo 建公司时不会自动装科目表，没科目表 → 没有日记账 → 内部对开单直接抛
「没有可用科目」。本脚本幂等：已经加载过就跳过。

跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/setup_hk_chart.py
"""

hk = env["res.company"].search([("name", "like", "香港")], limit=1)
if not hk:
    raise SystemExit("找不到香港主体，先跑 deploy/setup_multicompany.py")

if hk.chart_template:
    print("香港主体已加载科目表：%s" % hk.chart_template)
else:
    env["account.chart.template"].try_loading("hk", company=hk, install_demo=False)
    env.cr.commit()
    print("香港主体科目表：%s" % hk.chart_template)

journals = env["account.journal"].search([("company_id", "=", hk.id)])
print("香港日记账 %s 个：%s" % (len(journals), ", ".join(journals.mapped("code"))))

accounts = env["account.account"].search_count([("company_ids", "in", hk.id)])
print("香港可用科目 %s 个" % accounts)
if not accounts or not journals:
    raise SystemExit("科目表加载未生效，检查 l10n_hk 是否安装")
