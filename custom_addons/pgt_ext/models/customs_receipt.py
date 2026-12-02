from odoo import fields, models


class PgtCustomsReceipt(models.Model):
    """单一窗口回执：放行 / 查验 / 退单，回写到报关单的放行状态。"""

    _name = 'pgt.customs.receipt'
    _description = '单一窗口回执'
    _order = 'receipt_date desc, id desc'

    declaration_id = fields.Many2one('pgt.export.declaration', '报关单', ondelete='cascade', index=True)
    company_id = fields.Many2one(
        related='declaration_id.company_id', store=True, index=True, string='公司')
    receipt_no = fields.Char('回执编号', required=True, index=True)
    receipt_date = fields.Date('回执日期', default=fields.Date.context_today)
    status = fields.Selection([
        ('accepted', '已受理'),
        ('released', '已放行'),
        ('inspecting', '查验中'),
        ('held', '查验扣货'),
        ('rejected', '退单'),
    ], '回执状态', default='accepted', required=True)
    amount = fields.Monetary('申报金额', currency_field='currency_id')
    currency_id = fields.Many2one(related='declaration_id.currency_id')
    note = fields.Text('说明')

    _receipt_no_uniq = models.Constraint('unique (receipt_no)', '回执编号不能重复')
