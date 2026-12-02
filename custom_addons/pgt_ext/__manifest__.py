{
    'name': '芯片贸易 · 单证与本地化对接',
    'author': 'PengGeTou',
    'version': '19.0.1.0.0',
    'category': 'Accounting/Localizations',
    'summary': '单据影像档案 · 银行流水导入 · 汇率中间价 · 数电票开票池 · 单一窗口回执 · 报关单审批',
    'description': """
把「线下还在 Excel / 微信 / 邮箱里跑」的四条链路搬进系统：

1. 单据影像档案：报关单、发票、提单、箱单、合同统一挂附件，到期自动提醒。
2. 银行流水导入：银行导出的 CSV 直接生成银行流水行，按日期+金额+摘要去重。
3. 汇率中间价导入：按外汇中间价批量生成 res.currency.rate，外币折算不再手工敲。
4. 数电票开票池：从客户发票生成开票任务，登记 20 位数电票号码后归档。
5. 单一窗口回执：报关单回执（放行 / 查验 / 退单）批量回写报关单。
6. 报关单审批：经办提交 → 财务复核，未复核不得生成退税台账 / 综服结算单。
""",
    'depends': ['pgt_trade', 'account'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'security/multi_company.xml',
        'data/ir_sequence.xml',
        'data/ui_trim.xml',
        'views/document_views.xml',
        'views/bank_import_views.xml',
        'views/fx_rate_views.xml',
        'views/cn_invoice_views.xml',
        'views/customs_receipt_views.xml',
        'views/opening_import_views.xml',
        'views/approval_views.xml',
        'views/audit_log_views.xml',
        'views/menus.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
