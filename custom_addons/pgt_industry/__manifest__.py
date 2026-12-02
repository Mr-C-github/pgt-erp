{
    'name': '芯片贸易 · 行业功能补齐',
    'author': 'PengGeTou',
    'version': '19.0.1.0.0',
    'category': 'Inventory',
    'summary': '来料质检 IQC · 批次 DateCode · 替代料 · 库龄看板',
    'description': """
补齐社区版缺失的四项元器件贸易特性：
IQC 来料质检单（含原厂标签核验字段），批次 DateCode 与有效期，
产品替代料双向关系，库存库龄/呆滞看板。
""",
    'depends': ['base', 'stock', 'purchase', 'product', 'pgt_trade'],
    'data': [
        'security/ir.model.access.csv',
        'views/lot_views.xml',
        'views/alternative_views.xml',
        'views/iqc_views.xml',
        'views/aging_views.xml',
        'views/menus.xml',
    ],
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
