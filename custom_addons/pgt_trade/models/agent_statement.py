from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PgtAgentStatement(models.Model):
    """B · 综服代理结算单。

    B 路线的账务终点不是税务退库，而是「和综服对账」：
    综服按出口额结汇给你，扣服务费，差额就是你要盯的部分。
    """

    _name = 'pgt.agent.statement'
    _inherit = ['pgt.role.guard']
    _description = '综服结算单（B 路线）'
    _order = 'date desc, id desc'

    name = fields.Char('结算单号', default='/', copy=False, required=True)
    declaration_id = fields.Many2one('pgt.export.declaration', '报关单', required=True, ondelete='cascade')
    agent_id = fields.Many2one(related='declaration_id.agent_id', store=True, readonly=False)
    company_id = fields.Many2one(related='declaration_id.company_id', store=True)
    currency_id = fields.Many2one(related='declaration_id.currency_id', store=True)
    date = fields.Date('结算日期', default=fields.Date.context_today)

    export_amount = fields.Monetary('出口额', compute='_compute_amounts', store=True, currency_field='currency_id')
    fee_rate = fields.Float('服务费率 %', default=0.5, digits=(5, 3))
    fee_amount = fields.Monetary('服务费', compute='_compute_amounts', store=True, currency_field='currency_id')
    expected_net = fields.Monetary('应结金额', compute='_compute_amounts', store=True, currency_field='currency_id')
    received_amount = fields.Monetary('实结金额', currency_field='currency_id')
    diff_amount = fields.Monetary('差额', compute='_compute_amounts', store=True, currency_field='currency_id')

    state = fields.Selection([
        ('draft', '待对账'),
        ('reconciled', '已对账'),
        ('disputed', '有争议'),
    ], '状态', default='draft', required=True)
    note = fields.Text('备注')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('pgt.agent.statement') or '/'
        return super().create(vals_list)

    @api.depends('declaration_id.declaration_amount', 'fee_rate', 'received_amount')
    def _compute_amounts(self):
        for rec in self:
            gross = rec.declaration_id.declaration_amount
            fee = gross * rec.fee_rate / 100.0
            net = gross - fee
            rec.export_amount = gross
            rec.fee_amount = fee
            rec.expected_net = net
            rec.diff_amount = rec.received_amount - net

    @api.onchange('declaration_id')
    def _onchange_declaration(self):
        if self.declaration_id and self.declaration_id.route != 'b_agent':
            raise UserError('该报关单走的是 A 路线，不能生成综服结算。')

    def action_reconcile(self):
        self._pgt_require('finance', _('综服结算对账'))
        for rec in self:
            if not rec.received_amount:
                raise UserError('先录入综服实结金额再对账。')
            tolerance = rec.declaration_id.tolerance or 0.0
            if rec.export_amount and abs(rec.diff_amount) / rec.export_amount * 100.0 > tolerance:
                # 不抛异常：异常会让事务回滚，"已标记为有争议"就成了一句空话。
                rec.state = 'disputed'
                return {
                    'type': 'ir.actions.client',
                    'tag': 'display_notification',
                    'params': {
                        'title': '差额超容差',
                        'message': '差额 %.2f 超出容差 %.2f%%，已标记为「有争议」。' % (
                            rec.diff_amount, tolerance),
                        'type': 'warning',
                        'sticky': False,
                    },
                }
            rec.state = 'reconciled'
