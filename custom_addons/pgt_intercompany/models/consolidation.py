"""合并抵消：把集团内部的收入与成本对冲掉，只看对外的真实数。

口径：
- 收入 = income / income_other 类科目余额取负
- 成本 = expense / expense_direct_cost / expense_depreciation 类科目余额
- 内部交易 = 往来单位属于集团内其他主体 partner 的行
- 各主体本位币不同，统一按报告币种、按凭证日期汇率折算

未实现利润不自动剔除：需要按「内部采购仍在库存」的实际数量与周转计算，
本模块只给出内部交易额，剔除交给库存侧口径。
"""

from odoo import _, api, fields, models

REVENUE_TYPES = ('income', 'income_other')
COST_TYPES = ('expense', 'expense_direct_cost', 'expense_depreciation')


class PgtConsolidationLine(models.TransientModel):
    _name = 'pgt.consolidation.line'
    _description = '合并抵消明细'

    run_id = fields.Many2one('pgt.consolidation.run', ondelete='cascade')
    company_id = fields.Many2one('res.company', '主体', readonly=True)
    currency_id = fields.Many2one(related='run_id.currency_id')
    revenue = fields.Monetary('对外收入', currency_field='currency_id', readonly=True)
    cost = fields.Monetary('对外成本', currency_field='currency_id', readonly=True)
    internal_revenue = fields.Monetary(
        '内部收入', currency_field='currency_id', readonly=True,
        help='来自关联方的收入，合并时需抵消')
    internal_cost = fields.Monetary(
        '内部成本', currency_field='currency_id', readonly=True,
        help='支付给关联方的成本，合并时需抵消')
    ar_internal = fields.Monetary('内部应收', currency_field='currency_id', readonly=True)
    ap_internal = fields.Monetary('内部应付', currency_field='currency_id', readonly=True)
    margin = fields.Monetary('对外毛利', currency_field='currency_id', readonly=True)


class PgtConsolidationRun(models.TransientModel):
    _name = 'pgt.consolidation.run'
    _inherit = ['pgt.role.guard']
    _description = '合并抵消测算'

    date_from = fields.Date('开始日期', required=True)
    date_to = fields.Date('结束日期', required=True)
    company_ids = fields.Many2many(
        'res.company', string='合并范围', required=True,
        help='本次合并报表涵盖的公司范围')
    currency_id = fields.Many2one(
        'res.currency', '报告币种', required=True,
        default=lambda self: self.env.company.currency_id)

    line_ids = fields.One2many('pgt.consolidation.line', 'run_id', '明细', readonly=True)
    internal_amount = fields.Monetary(
        '内部交易额', currency_field='currency_id', readonly=True)
    group_revenue = fields.Monetary(
        '合并收入', currency_field='currency_id', readonly=True)
    group_cost = fields.Monetary(
        '合并成本', currency_field='currency_id', readonly=True)
    group_margin = fields.Monetary(
        '合并毛利', currency_field='currency_id', readonly=True)
    group_margin_percent = fields.Float('合并毛利率 %', readonly=True)
    unrealized_profit = fields.Monetary(
        '未实现利润', currency_field='currency_id', readonly=True,
        help='期末仍在集团库存的内部利润，已从合并毛利中剔除')
    deals_missing_cost = fields.Integer(
        '缺成本数据的对开单', readonly=True,
        help='这些单没填境内成本单价，未实现利润无法计算，合并毛利会偏高')

    ar_ap_gap = fields.Monetary(
        '内部往来差额', currency_field='currency_id', readonly=True,
        help='理想值为 0；不为 0 说明两侧有一张票没入账或金额不一致')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if 'company_ids' in fields_list and not res.get('company_ids'):
            res['company_ids'] = [(6, 0, self.env['res.company'].search([]).ids)]
        if 'date_from' in fields_list and not res.get('date_from'):
            today = fields.Date.context_today(self)
            res['date_from'] = today.replace(month=1, day=1)
        if 'date_to' in fields_list and not res.get('date_to'):
            res['date_to'] = fields.Date.context_today(self)
        return res

    def _unrealized_profit(self, companies):
        """集团内部利润里、期末还压在库存中的那部分。

        口径：只看已入账、买方在合并范围内的对开单；缺境内成本单价的单不猜，
        单独计数返回，让使用方知道这个数还差哪几张单。
        """
        deals = self.env['pgt.intercompany.deal'].sudo().search([
            ('state', '=', 'posted'),
            ('date', '>=', self.date_from),
            ('date', '<=', self.date_to),
            ('buyer_company_id', 'in', companies.ids),
        ])
        unrealized = 0.0
        missing = 0
        for deal in deals:
            if not (deal.unit_cost and deal.qty):
                missing += 1
                continue
            if not deal.remain_qty:
                continue
            unrealized += deal.trade_currency_id._convert(
                deal.unrealized_profit, self.currency_id,
                deal.buyer_company_id, deal.date or self.date_to, round=False)
        return (unrealized, missing)

    def action_compute(self):
        self.ensure_one()
        self._pgt_require('consolidation', _('合并抵消测算'))
        companies = self.company_ids
        if not companies:
            return False
        # 合并要跨主体读账，多公司规则会挡掉其他主体，这里用 sudo + 显式公司上下文
        MoveLine = self.env['account.move.line'].sudo().with_context(
            allowed_company_ids=companies.ids)
        sister_partners = companies.partner_id
        domain = [
            ('parent_state', '=', 'posted'),
            ('date', '>=', self.date_from),
            ('date', '<=', self.date_to),
            ('company_id', 'in', companies.ids),
        ]
        lines = MoveLine.search(domain)

        rows = {}
        for company in companies:
            rows[company.id] = {
                'company_id': company.id,
                'revenue': 0.0, 'cost': 0.0,
                'internal_revenue': 0.0, 'internal_cost': 0.0,
                'ar_internal': 0.0, 'ap_internal': 0.0,
            }

        for line in lines:
            company = line.company_id
            row = rows.get(company.id)
            if row is None:
                continue
            is_internal = line.partner_id and line.partner_id in sister_partners
            amount = company.currency_id._convert(
                line.balance, self.currency_id, company, line.date or self.date_to,
                round=False)
            account_type = line.account_id.account_type
            if account_type in REVENUE_TYPES:
                revenue = -amount
                row['revenue'] += revenue
                if is_internal:
                    row['internal_revenue'] += revenue
            elif account_type in COST_TYPES:
                row['cost'] += amount
                if is_internal:
                    row['internal_cost'] += amount
            elif is_internal and account_type == 'asset_receivable':
                row['ar_internal'] += amount
            elif is_internal and account_type == 'liability_payable':
                row['ap_internal'] += amount

        self.line_ids.unlink()
        self.line_ids = [(0, 0, {
            'company_id': row['company_id'],
            'revenue': row['revenue'],
            'cost': row['cost'],
            'internal_revenue': row['internal_revenue'],
            'internal_cost': row['internal_cost'],
            'ar_internal': row['ar_internal'],
            'ap_internal': row['ap_internal'],
            'margin': row['revenue'] - row['cost'],
        }) for row in rows.values()]

        total_revenue = sum(r['revenue'] for r in rows.values())
        total_cost = sum(r['cost'] for r in rows.values())
        internal_revenue = sum(r['internal_revenue'] for r in rows.values())
        internal_cost = sum(r['internal_cost'] for r in rows.values())
        ar_total = sum(r['ar_internal'] for r in rows.values())
        ap_total = sum(r['ap_internal'] for r in rows.values())

        unrealized, missing = self._unrealized_profit(companies)

        self.group_revenue = total_revenue - internal_revenue
        # 未实现利润加回成本：存货里多出来的那部分利润不能在合并毛利里兑现
        self.group_cost = total_cost - internal_cost + unrealized
        self.unrealized_profit = unrealized
        self.deals_missing_cost = missing
        self.internal_amount = max(internal_revenue, internal_cost)
        self.group_margin = self.group_revenue - self.group_cost
        self.group_margin_percent = (
            self.group_margin / self.group_revenue * 100.0) if self.group_revenue else 0.0
        self.ar_ap_gap = ar_total + ap_total
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'pgt.consolidation.run',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }
