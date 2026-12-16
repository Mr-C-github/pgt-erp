{
    'name': '芯片贸易 · 客户门户',
    'author': 'PengGeTou',
    'version': '19.0.1.0.1',
    'category': 'Website',
    'summary': '客户自助查报关单 · 下载 PDF · 查看发票',
    'description': """
把报关单开放到门户：客户登录后只看得到自己的单证，可下载报关单 PDF，
付款与发票沿用 Odoo 标准门户。

权限有三层，缺一层就会串号：
1. ir.model.access：门户组只读；
2. ir.rule：domain 限定 partner_id = 当前用户的商业伙伴；
3. access_token：分享链接带 token 才能免登录查看。
""",
    'depends': ['pgt_trade', 'portal'],
    'data': [
        'security/portal_security.xml',
        'security/ir.model.access.csv',
        'views/portal_templates.xml',
        'views/declaration_portal_actions.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
