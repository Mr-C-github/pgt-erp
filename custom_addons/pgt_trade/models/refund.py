from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PgtTaxRefund(models.Model):
    """A · 自营退税台账。

    自研的边界就在这里：本模型只做「应退税额计算 + 台账」，不含申报提交。
    申报交给第三方申报软件（导出文件），这是硬边界，不要在本模块里尝试直连税务局。
    """

    _name = 'pgt.tax.refund'
    _inherit = ['pgt.role.guard']
    _description = '退税台账（A 路线）'
    _order = 'create_date desc, id desc'

    declaration_id = fields.Many2one('pgt.export.declaration', '报关单', required=True, ondelete='cascade')
    company_id = fields.Many2one(related='declaration_id.company_id', store=True)
    # 退税额是人民币口径：计税基数取本位币，不跟报关币种走，否则 USD 单会算成 USD。
    currency_id = fields.Many2one(related='declaration_id.company_currency_id', store=True)
    date = fields.Date('建账日期', default=fields.Date.context_today)

    tax_base = fields.Monetary('计税金额', compute='_compute_refund', store=True, currency_field='currency_id')
    refund_amount = fields.Monetary('应退税额', compute='_compute_refund', store=True, currency_field='currency_id')
    effective_rate = fields.Float('综合退税率 %', compute='_compute_refund', store=True, digits=(5, 2))

    state = fields.Selection([
        ('draft', '待确认'),
        ('confirmed', '已确认'),
        ('filed', '已申报'),
        ('received', '已退库'),
    ], '状态', default='draft', required=True)

    export_file = fields.Binary('申报导出文件', attachment=True)
    export_filename = fields.Char('导出文件名')
    note = fields.Text('备注')

    @api.depends('declaration_id.input_invoice_ids.net_amount_company',
                 'declaration_id.line_ids.subtotal', 'declaration_id.line_ids.tax_rate')
    def _compute_refund(self):
        """计税依据是「购进金额」，不是出口售价（2026-12-02 修）。

        外贸企业免退税的应退税额 = 增值税专用发票不含税金额 × 退税率。
        原实现拿报关金额当计税基数，会按售价退税，虚高且不合规。
        多 HS 编码时按各行报关金额占比分摊购进金额；金额一律取本位币口径。
        """
        for rec in self:
            lines = rec.declaration_id.line_ids
            decl_total = sum(lines.mapped('subtotal'))
            cost_base = sum(rec.declaration_id.input_invoice_ids.mapped('net_amount_company'))
            if not decl_total or not cost_base:
                rec.tax_base = 0.0
                rec.refund_amount = 0.0
                rec.effective_rate = 0.0
                continue
            # 加权平均退税率：按报关金额占比把各行税率合成一个
            weighted_rate = sum(l.subtotal * l.tax_rate for l in lines) / decl_total
            rec.tax_base = cost_base
            rec.effective_rate = weighted_rate
            rec.refund_amount = cost_base * weighted_rate / 100.0

    def action_confirm(self):
        self._pgt_require('finance', _('确认退税台账'))
        for rec in self:
            if not rec.refund_amount:
                raise UserError('应退税额为 0，先检查报关明细的 HS 编码是否在退税率表里。')
            rec.state = 'confirmed'

    def action_mark_filed(self):
        self._pgt_require('finance', _('标记已申报'))
        self.write({'state': 'filed'})

    def action_mark_received(self):
        self._pgt_require('finance', _('登记退税款到账'))
        self.write({'state': 'received'})
