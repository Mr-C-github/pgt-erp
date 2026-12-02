{
    'name': '芯片贸易 · 固定资产',
    'author': 'PengGeTou',
    'version': '19.0.1.0.0',
    'category': 'Accounting',
    'summary': '资产卡片 · 直线法月度折旧 · 自动生成折旧凭证',
    'description': """
社区版不含 account_asset（企业版）。芯片贸易真正的固定资产只有测试设备、模具、
办公设备几类，按直线法按月折旧即可满足核算与审计要求。

- 资产卡片：原值、残值率、使用年限、折旧科目、累计折旧、账面净值。
- 折旧执行：按月生成折旧明细并过账，可重复执行（幂等，不重复计提）。
- 处置：关闭资产，停止折旧。
""",
    'depends': ['account', 'pgt_trade'],
    'data': [
        'security/ir.model.access.csv',
        'views/asset_views.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
