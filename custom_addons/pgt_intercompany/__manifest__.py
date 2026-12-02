{
    'name': '芯片贸易 · 内部购销与合并抵消',
    'author': 'PengGeTou',
    'version': '19.0.1.0.0',
    'category': 'Accounting/Consolidation',
    'summary': '境内出口 ↔ 离岸采购对开单 · 内部调拨 · 内部往来对账 · 合并抵消',
    'description': """
多主体经营下最容易出现两笔账对不上的地方：

1. 对开单：境内主体出口给离岸主体、离岸主体据此入采购，两张票同币种同金额，
   汇率各自按本公司口径折算，避免「两边金额永远差一点」。
2. 内部调拨：同一张单在过账时生成仓库间调拨，票与货不脱节。
3. 内部往来：应收应付只在集团内互欠，合并时必须对冲。
4. 合并抵消：内部收入与内部成本对冲，得出对外的真实收入、成本与毛利。

未实现利润（货还在集团库存里）不在本模块自动剔除，需要按库存周转另行计算。
""",
    'depends': ['pgt_trade', 'account', 'stock'],
    'data': [
        'security/ir.model.access.csv',
        'security/multi_company.xml',
        'data/ir_sequence.xml',
        'views/intercompany_views.xml',
        'views/consolidation_views.xml',
        'views/menus.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
