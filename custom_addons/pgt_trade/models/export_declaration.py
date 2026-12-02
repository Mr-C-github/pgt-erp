from odoo import api, fields, models
from odoo.exceptions import UserError


class PgtExportDeclaration(models.Model):
    """出口报关单 —— A / B 两条路线共用的同一份单据。

    三单匹配 = ①收汇金额 ↔ 报关金额在容差内；②进项发票（购进成本）存在且不高于报关金额。
    进项发票是计税依据，与出口售价本就不等，不参与「三者相等」的比较。
    """

    _name = 'pgt.export.declaration'
    _description = '出口报关单'
    _inherit = ['pgt.role.guard']
    _order = 'date desc, id desc'

    name = fields.Char('报关单号', required=True, copy=False, default='/', index=True)
    partner_id = fields.Many2one('res.partner', '外商 / 客户', required=True)
    date = fields.Date('申报日期', default=fields.Date.context_today, required=True)
    company_id = fields.Many2one('res.company', '公司', default=lambda self: self.env.company, required=True)
    currency_id = fields.Many2one('res.currency', '结算币种', default=lambda self: self.env.company.currency_id, required=True)

    # ---- 出账路径分支：这是两条路线唯一的开关 ----
    route = fields.Selection([
        ('a_self', 'A · 自营退税'),
        ('b_agent', 'B · 综服代理'),
    ], '退税路线', required=True, default='a_self', index=True)
    agent_id = fields.Many2one('res.partner', '外贸综服 / 代理',
                               help='仅 B 路线填写，申报与退税由该主体完成')

    tolerance = fields.Float('匹配容差 %', default=1.0,
                             help='三单金额互相差值在容差内视为匹配')

    line_ids = fields.One2many('pgt.declaration.line', 'declaration_id', '报关明细')
    input_invoice_ids = fields.One2many('pgt.input.invoice', 'declaration_id', '进项发票')
    fx_receipt_ids = fields.One2many('pgt.fx.receipt', 'declaration_id', '收汇记录')

    refund_ids = fields.One2many('pgt.tax.refund', 'declaration_id', '退税台账')
    statement_ids = fields.One2many('pgt.agent.statement', 'declaration_id', '综服结算')

    declaration_amount = fields.Monetary('报关金额', compute='_compute_amounts', store=True, currency_field='currency_id')
    invoice_amount = fields.Monetary('进项发票金额', compute='_compute_amounts', store=True, currency_field='currency_id')
    receipt_amount = fields.Monetary('收汇金额', compute='_compute_amounts', store=True, currency_field='currency_id')

    # 匹配必须换算到本位币再比：外币报关单的报关额与收汇额不在同一币种，
    # 直接相减恒判不匹配（2026-12-02 实测：1000 USD 对比 7200 CNY 即 mismatch）。
    company_currency_id = fields.Many2one(related='company_id.currency_id', string='本位币')
    declaration_amount_company = fields.Monetary('报关金额（本位币）', compute='_compute_amounts',
                                                 store=True, currency_field='company_currency_id')
    cost_amount_company = fields.Monetary('购进成本（本位币）', compute='_compute_amounts',
                                          store=True, currency_field='company_currency_id')

    match_state = fields.Selection([
        ('missing', '单据不全'),
        ('mismatch', '金额不匹配'),
        ('matched', '三单匹配'),
    ], '三单状态', compute='_compute_match_state', store=True)

    # ---- 单票利润（2026-12-02 加）：芯片贸易的决策指标，四张自研表都有数据后才能算 ----
    refund_amount_company = fields.Monetary('退税收入（本位币）', compute='_compute_profit',
                                            store=True, currency_field='company_currency_id')
    agent_fee_company = fields.Monetary('综服服务费（本位币）', compute='_compute_profit',
                                        store=True, currency_field='company_currency_id')
    gross_profit_company = fields.Monetary('单票毛利（本位币）', compute='_compute_profit',
                                           store=True, currency_field='company_currency_id')
    margin_percent = fields.Float('毛利率 %', compute='_compute_profit', store=True, digits=(5, 2))
    capital_days = fields.Integer('资金占用天数', compute='_compute_profit', store=True,
                                  help='从最早一张进项发票到最后一笔收汇的天数，衡量垫资压力')

    @api.depends('declaration_amount_company', 'cost_amount_company', 'currency_id', 'match_state',
                 'refund_ids.refund_amount', 'statement_ids.fee_amount', 'statement_ids.date',
                 'input_invoice_ids.date', 'fx_receipt_ids.date')
    def _compute_profit(self):
        """毛利 = 出口额 - 购进成本 + 退税收入 - 综服服务费。

        四项口径必须一致地落在本位币上，否则 USD 单会把外汇当人民币加进去。
        退税收入只统计已建账的台账；综服服务费按结算单日期汇率折算。
        """
        for rec in self:
            if rec.match_state != 'matched':
                # 单据不齐时算出来的毛利是噪声：缺成本会显示 99%，比不显示更危险。
                rec.refund_amount_company = 0.0
                rec.agent_fee_company = 0.0
                rec.gross_profit_company = 0.0
                rec.margin_percent = 0.0
                rec.capital_days = 0
                continue
            refund = sum(rec.refund_ids.mapped('refund_amount'))
            fee = sum(
                rec.currency_id._convert(st.fee_amount, rec.company_currency_id,
                                         rec.company_id, st.date or rec.date or fields.Date.context_today(rec))
                for st in rec.statement_ids
            )
            rec.refund_amount_company = refund
            rec.agent_fee_company = fee
            revenue = rec.declaration_amount_company
            rec.gross_profit_company = revenue - rec.cost_amount_company + refund - fee
            rec.margin_percent = (rec.gross_profit_company / revenue * 100.0) if revenue else 0.0
            invoice_dates = [d for d in rec.input_invoice_ids.mapped('date') if d]
            receipt_dates = [d for d in rec.fx_receipt_ids.mapped('date') if d]
            if invoice_dates and receipt_dates:
                rec.capital_days = max((max(receipt_dates) - min(invoice_dates)).days, 0)
            else:
                rec.capital_days = 0

    @api.depends('line_ids.subtotal', 'input_invoice_ids.amount', 'fx_receipt_ids.amount_company',
                 'currency_id', 'date')
    def _compute_amounts(self):
        # 匹配判据统一用本位币；展示字段仍保留报关币种原值，口径不能混。
        for rec in self:
            rec.declaration_amount = sum(rec.line_ids.mapped('subtotal'))
            rec.invoice_amount = sum(rec.input_invoice_ids.mapped('amount'))
            rec.receipt_amount = sum(rec.fx_receipt_ids.mapped('amount_company'))
            rec.declaration_amount_company = rec.currency_id._convert(
                rec.declaration_amount, rec.company_currency_id, rec.company_id, rec.date or fields.Date.context_today(rec))
            rec.cost_amount_company = sum(
                rec.input_invoice_ids.mapped('net_amount_company'))

    @api.depends('declaration_amount_company', 'invoice_amount', 'receipt_amount', 'tolerance',
                 'input_invoice_ids', 'fx_receipt_ids')
    def _compute_match_state(self):
        """三单匹配的两条独立判据（2026-12-02 修：原实现把三者当同一金额比，实际必错）。

        1. 收汇金额 ↔ 报关金额：外汇是否全额收回，差额受容差约束。两者都在本位币口径。
        2. 进项发票金额：这是购进成本，与出口售价本就不等，
           只校验「有、且不高于报关金额」——成本高于售价说明台账录错了。
        """
        for rec in self:
            if not rec.line_ids or not rec.input_invoice_ids or not rec.fx_receipt_ids:
                rec.match_state = 'missing'
                continue
            declared = rec.declaration_amount_company
            if not declared:
                rec.match_state = 'mismatch'
                continue
            # 判据一：收汇 vs 报关（同为申报日汇率折算后的本位币）
            gap = abs(declared - rec.receipt_amount)
            if gap > declared * rec.tolerance / 100.0:
                rec.match_state = 'mismatch'
                continue
            # 判据二：进项发票必须存在且不高于报关金额
            if rec.cost_amount_company <= 0 or rec.cost_amount_company > declared:
                rec.match_state = 'mismatch'
                continue
            rec.match_state = 'matched'

    # ---- 分支出账动作 ----
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('pgt.export.declaration') or '/'
        return super().create(vals_list)

    def action_create_refund(self):
        """A 路线：按退税率表生成退税台账。"""
        self.ensure_one()
        if self.route != 'a_self':
            raise UserError('只有「A · 自营退税」路线才能生成退税台账。')
        if self.match_state != 'matched':
            raise UserError('三单未匹配，不能计税。请先补齐报关、进项发票与收汇。')
        return self.env['pgt.tax.refund'].create({'declaration_id': self.id})

    def action_create_statement(self):
        """B 路线：生成综服结算单。"""
        self.ensure_one()
        if self.route != 'b_agent':
            raise UserError('只有「B · 综服代理」路线才能生成结算单。')
        if not self.agent_id:
            raise UserError('B 路线必须指定外贸综服。')
        return self.env['pgt.agent.statement'].create({'declaration_id': self.id})


class PgtDeclarationLine(models.Model):
    _name = 'pgt.declaration.line'
    _description = '报关明细'

    declaration_id = fields.Many2one('pgt.export.declaration', '报关单', required=True, ondelete='cascade')
    currency_id = fields.Many2one(related='declaration_id.currency_id', store=True)

    product_name = fields.Char('品名', required=True)
    hs_code = fields.Char('HS 编码 / 商品编码', required=True)
    lot_ref = fields.Char('批次 / DateCode', help='同型号不同批次成本不同，必须记')
    qty = fields.Float('数量', digits='Product Unit of Measure', default=1.0)
    price_unit = fields.Monetary('单价', currency_field='currency_id')
    subtotal = fields.Monetary('金额', compute='_compute_subtotal', store=True, currency_field='currency_id')

    tax_rate = fields.Float('退税率 %', compute='_compute_tax_rate', store=True, digits=(5, 2))
    refund_amount = fields.Monetary('应退税额(按售价估算)', compute='_compute_tax_rate', store=True, currency_field='currency_id',
                                   help='仅作参考：出口金额 × 退税率。实际退税以进项发票购进金额为计税依据，见退税台账。')

    @api.depends('qty', 'price_unit')
    def _compute_subtotal(self):
        for rec in self:
            rec.subtotal = rec.qty * rec.price_unit

    @api.depends('hs_code', 'subtotal', 'declaration_id.date')
    def _compute_tax_rate(self):
        rate_model = self.env['pgt.tax.rate']
        for rec in self:
            rate = rate_model.rate_for(rec.hs_code, rec.declaration_id.date)
            rec.tax_rate = rate
            rec.refund_amount = rec.subtotal * rate / 100.0


class PgtInputInvoice(models.Model):
    _name = 'pgt.input.invoice'
    _description = '进项增值税专用发票'

    company_id = fields.Many2one(related='declaration_id.company_id', store=True, index=True, string='公司')
    declaration_id = fields.Many2one('pgt.export.declaration', '报关单', ondelete='cascade')
    company_currency_id = fields.Many2one(related='declaration_id.company_currency_id',
                                          store=True, string='本位币')
    currency_id = fields.Many2one('res.currency', default=lambda self: self.env.company.currency_id)
    number = fields.Char('发票号码', required=True)
    date = fields.Date('开票日期', default=fields.Date.context_today)
    supplier_id = fields.Many2one('res.partner', '供应商')
    amount = fields.Monetary('价税合计', currency_field='currency_id')
    tax_amount = fields.Monetary('进项税额', currency_field='currency_id')
    # 匹配与计税都按本位币：外币专票不折算，数量级会直接错。
    net_amount_company = fields.Monetary('不含税金额（本位币）', compute='_compute_company_amounts',
                                        store=True, currency_field='company_currency_id')
    amount_company = fields.Monetary('价税合计（本位币）', compute='_compute_company_amounts',
                                     store=True, currency_field='company_currency_id')

    @api.depends('amount', 'tax_amount', 'currency_id', 'date', 'declaration_id.company_currency_id')
    def _compute_company_amounts(self):
        for rec in self:
            company = rec.declaration_id.company_id or rec.env.company
            if rec.currency_id == rec.company_currency_id:
                rec.amount_company = rec.amount
                rec.net_amount_company = rec.amount - rec.tax_amount
                continue
            rate_date = rec.date or fields.Date.context_today(rec)
            rec.amount_company = rec.currency_id._convert(
                rec.amount, rec.company_currency_id, company, rate_date)
            rec.net_amount_company = rec.currency_id._convert(
                rec.amount - rec.tax_amount, rec.company_currency_id, company, rate_date)


class PgtFxReceipt(models.Model):
    _name = 'pgt.fx.receipt'
    _description = '收汇记录'

    company_id = fields.Many2one(related='declaration_id.company_id', store=True, index=True, string='公司')
    declaration_id = fields.Many2one('pgt.export.declaration', '报关单', ondelete='cascade')
    currency_id = fields.Many2one('res.currency', default=lambda self: self.env.company.currency_id)
    date = fields.Date('收汇日期', default=fields.Date.context_today)
    amount = fields.Monetary('原币金额', currency_field='currency_id', help='B 路线下这里是综服结汇给你的金额')
    exchange_rate = fields.Float('汇率', default=1.0, digits=(16, 6))
    amount_company = fields.Monetary('本位币金额', compute='_compute_amount_company', store=True,
                                    currency_field='company_currency_id')
    company_currency_id = fields.Many2one(related='declaration_id.company_id.currency_id',
                                          string='本位币')

    @api.depends('amount', 'exchange_rate')
    def _compute_amount_company(self):
        for rec in self:
            rec.amount_company = rec.amount * (rec.exchange_rate or 1.0)
