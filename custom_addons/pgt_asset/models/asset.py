from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PgtAsset(models.Model):
    _name = 'pgt.asset'
    _description = '固定资产卡片'
    _inherit = ['mail.thread', 'pgt.role.guard']
    _order = 'acquisition_date desc, id desc'

    name = fields.Char('资产名称', required=True, tracking=True)
    code = fields.Char('资产编号', required=True, copy=False)
    category = fields.Selection([
        ('testing', '测试设备'),
        ('mould', '模具治具'),
        ('office', '办公设备'),
        ('vehicle', '运输工具'),
        ('other', '其他'),
    ], '资产类别', default='testing', required=True)
    partner_id = fields.Many2one('res.partner', '供应商')
    acquisition_date = fields.Date('启用日期', required=True, default=fields.Date.context_today)
    cost = fields.Monetary('原值', currency_field='currency_id', required=True)
    salvage_rate = fields.Float('残值率 %', default=5.0)
    useful_years = fields.Float('使用年限', default=5.0, required=True)
    currency_id = fields.Many2one('res.currency', default=lambda self: self.env.company.currency_id)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    journal_id = fields.Many2one('account.journal', '折旧日记账',
                                 domain=[('type', '=', 'general')])
    expense_account_id = fields.Many2one('account.account', '折旧费用科目')
    accumulated_account_id = fields.Many2one('account.account', '累计折旧科目')
    state = fields.Selection([
        ('draft', '草稿'),
        ('running', '计提中'),
        ('closed', '已处置'),
    ], '状态', default='draft', tracking=True)

    depreciation_line_ids = fields.One2many('pgt.asset.depreciation', 'asset_id', '折旧明细')
    accumulated = fields.Monetary('累计折旧', compute='_compute_values', store=True, currency_field='currency_id')
    book_value = fields.Monetary('账面净值', compute='_compute_values', store=True, currency_field='currency_id')
    monthly_depreciation = fields.Monetary('月折旧额', compute='_compute_values', store=True,
                                          currency_field='currency_id')

    _code_uniq = models.Constraint('unique (company_id, code)', '同一公司下资产编号不能重复')

    @api.depends('cost', 'salvage_rate', 'useful_years', 'depreciation_line_ids.amount')
    def _compute_values(self):
        for rec in self:
            months = max(rec.useful_years * 12.0, 1.0)
            depreciable = rec.cost * (1 - rec.salvage_rate / 100.0)
            rec.monthly_depreciation = depreciable / months
            rec.accumulated = sum(rec.depreciation_line_ids.mapped('amount'))
            rec.book_value = rec.cost - rec.accumulated

    def action_activate(self):
        for rec in self:
            if not (rec.expense_account_id and rec.accumulated_account_id and rec.journal_id):
                raise UserError(_('请先填写折旧日记账、折旧费用科目、累计折旧科目。'))
            rec.state = 'running'

    def action_close(self):
        self._pgt_require('finance', _('资产关账'))
        self.write({'state': 'closed'})

    def action_run_depreciation(self):
        self._pgt_require('finance', _('计提折旧'))
        """按月计提，幂等到当期为止：已计提的月份不会重复生成。"""
        today = fields.Date.context_today(self)
        for rec in self.filtered(lambda a: a.state == 'running'):
            done = {line.period for line in rec.depreciation_line_ids}
            period = rec.acquisition_date.replace(day=1)
            created = 0
            while period <= today:
                if period not in done:
                    amount = min(rec.monthly_depreciation,
                                 rec.cost * (1 - rec.salvage_rate / 100.0) - rec.accumulated)
                    if amount <= 0.005:
                        break
                    move = rec._create_depreciation_move(period, amount)
                    self.env['pgt.asset.depreciation'].create({
                        'asset_id': rec.id,
                        'period': period,
                        'amount': amount,
                        'move_id': move.id,
                    })
                    created += 1
                period += relativedelta(months=1)
            if created and rec.accumulated >= rec.cost * (1 - rec.salvage_rate / 100.0) - 0.005:
                rec.state = 'closed'

    def _create_depreciation_move(self, period, amount):
        self.ensure_one()
        period_end = period + relativedelta(months=1, days=-1)
        move = self.env['account.move'].create({
            'move_type': 'entry',
            'date': period_end,
            'journal_id': self.journal_id.id,
            'ref': _('%(asset)s 折旧 %(period)s') % {'asset': self.code, 'period': period.strftime('%Y-%m')},
            'line_ids': [
                (0, 0, {
                    'name': _('折旧 %s') % self.name,
                    'account_id': self.expense_account_id.id,
                    'debit': amount,
                    'credit': 0.0,
                }),
                (0, 0, {
                    'name': _('累计折旧 %s') % self.name,
                    'account_id': self.accumulated_account_id.id,
                    'debit': 0.0,
                    'credit': amount,
                }),
            ],
        })
        move.action_post()
        return move


class PgtAssetDepreciation(models.Model):
    _name = 'pgt.asset.depreciation'
    _description = '固定资产折旧明细'
    _order = 'period desc, id desc'

    asset_id = fields.Many2one('pgt.asset', '资产', required=True, ondelete='cascade')
    period = fields.Date('折旧期间', required=True)
    amount = fields.Monetary('折旧额', currency_field='currency_id')
    currency_id = fields.Many2one(related='asset_id.currency_id')
    move_id = fields.Many2one('account.move', '折旧凭证', readonly=True)

    _period_uniq = models.Constraint('unique (asset_id, period)', '同一资产同一期间不能重复计提')
