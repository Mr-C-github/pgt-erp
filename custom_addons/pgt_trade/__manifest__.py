{
    'name': '芯片贸易 · 退税与综服对账',
    'author': 'PengGeTou',
    'version': '19.0.1.0.1',
    'category': 'Accounting/Localizations',
    'summary': '报关单三单匹配 · A 自营退税计税 · B 综服代理对账',
    'description': """
共享数据层：报关单 + 报关明细 + 进项发票 + 收汇记录，用「三单匹配」判定单据完整性。
出账路径按 declaration.route 分两条：
A · 自营退税 -> 生成退税台账，按退税率表计税
B · 综服代理 -> 生成综服结算单，按费率扣服务费并与实收对账
退税率表独立成表，政策调整只改数据不改代码。
""",
    'depends': ['base', 'account', 'sale', 'purchase'],
    'data': [
        'security/groups.xml',
        'security/ir.model.access.csv',
        'security/multi_company.xml',
        'data/ir_sequence.xml',
        'views/tax_rate_views.xml',
        'views/export_declaration_views.xml',
        'views/refund_views.xml',
        'views/agent_statement_views.xml',
        'views/voucher_views.xml',
        'views/declaration_import_views.xml',
        'views/menus.xml',
    ],
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
