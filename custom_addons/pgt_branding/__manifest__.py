{
    'name': '碰个头 · 商用白标',
    'author': 'PengGeTou',
    'version': '19.0.1.0.0',
    'category': 'Hidden',
    'summary': '登录/门户去 Odoo 推广信息，统一产品标题与开源声明',
    'depends': ['web', 'portal'],
    'data': [
        'data/branding_params.xml',
        'views/branding_templates.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}