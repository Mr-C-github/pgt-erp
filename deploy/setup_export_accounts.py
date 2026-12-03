"""按主体填出口记账科目（自动凭证用）。

口径：
  境内主体（CN）四张基础科目 + 两个退税科目（没有就建）；
  香港离岸主体只填四张基础科目——离岸没有增值税退税，退税科目留空即「不做」，
  由 pgt_tax.refund._create_refund_voucher 判空跳过，不硬造科目。

跑法：
    odoo-venv/bin/python odoo-bin shell -c odoo.conf -d pgt_erp --no-http < deploy/setup_export_accounts.py
"""

CN = "CN"

for company in env["res.company"].search([]):
    wants_refund = (company.country_id.code or "").upper() == CN
    before = {f: company[f].id if company[f] else None for f in (
        "export_revenue_account_id", "export_cost_account_id", "export_receivable_account_id",
        "export_payable_account_id", "export_refund_receivable_account_id",
        "export_refund_income_account_id")}
    company._pgt_seed_export_accounts(create_missing=wants_refund)
    changed = [f for f in before if before[f] != (company[f].id if company[f] else None)]
    print("%-8s %s | 变更 %s" % (
        company.name, "退税科目：建/填" if wants_refund else "无退税（离岸）",
        "、".join(changed) or "无"))
    print("   收入=%s 成本=%s 应收=%s 应付=%s 退税应收=%s 退税收益=%s 日记账=%s" % (
        company.export_revenue_account_id.display_name or "空",
        company.export_cost_account_id.display_name or "空",
        company.export_receivable_account_id.display_name or "空",
        company.export_payable_account_id.display_name or "空",
        company.export_refund_receivable_account_id.display_name or "空",
        company.export_refund_income_account_id.display_name or "空",
        company._pgt_export_journal().code or "无",
    ))
    missing = [f for f in ("export_revenue_account_id", "export_cost_account_id",
                           "export_receivable_account_id", "export_payable_account_id")
               if not company[f]]
    if missing:
        print("   ⚠ 仍缺基础科目：%s（该主体审核报关单会报错）" % "、".join(missing))

env.cr.commit()
print("已提交。")
