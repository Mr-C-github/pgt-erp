"""把留痕挂到财务与贸易主表上。

只挂「会改金额、会改状态、会改审批」的表；明细行（line / item / depreciation）
不单独留痕——它们跟随主表，逐行记会让日志表爆炸且没有查询价值。
"""

from odoo import models


class PgtExportDeclaration(models.Model):
    _inherit = ['pgt.export.declaration', 'pgt.audit.mixin']
    _audit_fields = ['state', 'match_state', 'approval_state', 'route', 'currency_id']


class PgtFxReceipt(models.Model):
    _inherit = ['pgt.fx.receipt', 'pgt.audit.mixin']
    _audit_fields = ['state', 'amount', 'currency_id']


class PgtTaxRefund(models.Model):
    _inherit = ['pgt.tax.refund', 'pgt.audit.mixin']
    _audit_fields = ['state', 'refund_amount', 'declaration_id']


class PgtAgentStatement(models.Model):
    _inherit = ['pgt.agent.statement', 'pgt.audit.mixin']
    _audit_fields = ['state', 'received_amount', 'fee_rate', 'declaration_id']


class PgtAsset(models.Model):
    _inherit = ['pgt.asset', 'pgt.audit.mixin']
    _audit_fields = ['state', 'cost', 'useful_years', 'salvage_rate']
