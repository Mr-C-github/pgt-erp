"""内部购销对开单：一张单同时约束两侧的发票，金额与币种只允许有一个口径。

为什么不让两张发票各自手工录：实测两侧按各自汇率折算后必然差几分钱，
对账时会被当成差错反复追查。这里把「贸易币种 + 金额」定死，两张发票都用它。
"""

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PgtIntercompanyDeal(models.Model):
    _name = 'pgt.intercompany.deal'
    _description = '内部购销对开单'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'

    name = fields.Char('单号', default='/', copy=False, required=True)
    company_id = fields.Many2one(
        'res.company', '记账主体', index=True, default=lambda self: self.env.company,
        help='用哪家主体的视角看这张单；隔离规则按买卖双方取或，不影响两侧入账')
    deal_type = fields.Selection([
        ('export_to_hk', '境内出口 · 离岸采购'),
    ], '交易方向', default='export_to_hk', required=True,
        help='内部交易方向：境内主体出口至离岸主体')
    date = fields.Date('交易日', default=fields.Date.context_today, required=True)

    seller_company_id = fields.Many2one(
        'res.company', '境内主体', required=True,
        default=lambda self: self.env.company)
    buyer_company_id = fields.Many2one('res.company', '离岸主体', required=True)

    trade_currency_id = fields.Many2one(
        'res.currency', '结算币种', required=True,
        default=lambda self: self.env.company.currency_id)
    amount = fields.Monetary(
        '内部结算金额', currency_field='trade_currency_id', required=True,
        help='贸易货币结算金额；双方发票均使用此金额')
    seller_amount_company = fields.Monetary(
        '境内本位币金额', compute='_compute_amounts', store=True,
        currency_field='seller_currency_id',
        help='境内主体本位币金额')
    buyer_amount_company = fields.Monetary(
        '离岸本位币金额', compute='_compute_amounts', store=True,
        currency_field='buyer_currency_id',
        help='离岸主体本位币金额')
    seller_currency_id = fields.Many2one(
        related='seller_company_id.currency_id', store=True, string='境内本位币')
    buyer_currency_id = fields.Many2one(
        related='buyer_company_id.currency_id', store=True, string='离岸本位币')

    qty = fields.Float('内部转让数量', default=1.0, digits='Product Unit of Measure',
                       help='本单转让的实物数量，用于算未实现利润（缺省按 1 个计价单位）')
    unit_cost = fields.Monetary(
        '境内成本单价', currency_field='trade_currency_id',
        help='境内主体取得该批货的成本单价；留空则该单不参与未实现利润剔除')
    remain_qty = fields.Float(
        '期末仍在集团库存', digits='Product Unit of Measure',
        help='期末盘点后填：这批货有多少还没卖给集团外客户。留空视为全部已对外售出')
    internal_profit = fields.Monetary(
        '内部销售利润', compute='_compute_unrealized', store=True,
        currency_field='trade_currency_id',
        help='内部结算金额减去境内成本，即滞留在集团内部的利润')
    unrealized_profit = fields.Monetary(
        '未实现利润', compute='_compute_unrealized', store=True,
        currency_field='trade_currency_id',
        help='期末仍在集团库存的那部分内部利润，合并时必须从毛利里剔除')

    resale_price = fields.Monetary(
        '离岸对外售价', currency_field='trade_currency_id',
        help='离岸主体转售给集团外客户的单价，用于算内部交易毛利')
    margin_amount = fields.Monetary(
        '内部交易毛利', compute='_compute_margin', store=True,
        currency_field='trade_currency_id',
        help='离岸转售价减去内部采购价的差额（同币种）')
    margin_percent = fields.Float('毛利率 %', compute='_compute_margin', store=True)

    seller_partner_id = fields.Many2one(
        related='seller_company_id.partner_id', string='境内往来单位', store=True)
    buyer_partner_id = fields.Many2one(
        related='buyer_company_id.partner_id', string='离岸往来单位', store=True)
    seller_move_id = fields.Many2one('account.move', '境内发票', readonly=True, copy=False)
    purchase_move_id = fields.Many2one('account.move', '离岸发票', readonly=True, copy=False)
    declaration_id = fields.Many2one(
        'pgt.export.declaration', '关联报关单',
        help='境内出口报关单，留痕用于退税与海关核查')

    transfer_price_note = fields.Text(
        '转让定价依据',
        help='转让定价依据，用于审计与税务抗辩留存')
    state = fields.Selection([
        ('draft', '草稿'),
        ('posted', '已入账'),
        ('cancel', '已取消'),
    ], '状态', default='draft', required=True, copy=False)

    _deal_unique = models.Constraint(
        'unique(name)', '对开单号不能重复')

    @api.onchange('seller_company_id')
    def _onchange_seller_company(self):
        """默认把「另一个」主体填成离岸方，减少手选的错配。"""
        others = self.env['res.company'].search([('id', '!=', self.seller_company_id.id)], limit=1)
        if others:
            self.buyer_company_id = others

    @api.depends('amount', 'trade_currency_id', 'date',
                 'seller_company_id', 'buyer_company_id')
    def _compute_amounts(self):
        for deal in self:
            if not (deal.amount and deal.trade_currency_id and deal.seller_company_id):
                deal.seller_amount_company = 0.0
                deal.buyer_amount_company = 0.0
                continue
            date = deal.date or fields.Date.context_today(deal)
            deal.seller_amount_company = deal.trade_currency_id._convert(
                deal.amount, deal.seller_company_id.currency_id,
                deal.seller_company_id, date)
            deal.buyer_amount_company = (
                deal.trade_currency_id._convert(
                    deal.amount, deal.buyer_company_id.currency_id,
                    deal.buyer_company_id, date)
                if deal.buyer_company_id else 0.0)

    @api.depends('amount', 'qty', 'unit_cost', 'remain_qty', 'state')
    def _compute_unrealized(self):
        for deal in self:
            if deal.unit_cost and deal.qty:
                deal.internal_profit = deal.amount - deal.qty * deal.unit_cost
            else:
                deal.internal_profit = 0.0
            if deal.internal_profit and deal.remain_qty and deal.qty:
                ratio = min(deal.remain_qty / deal.qty, 1.0)
                deal.unrealized_profit = deal.internal_profit * ratio
            else:
                deal.unrealized_profit = 0.0

    @api.depends('resale_price', 'amount')
    def _compute_margin(self):
        for deal in self:
            deal.margin_amount = deal.resale_price - deal.amount
            deal.margin_percent = (
                deal.margin_amount / deal.amount * 100.0) if deal.amount else 0.0

    @api.constrains('qty', 'remain_qty')
    def _check_remain_qty(self):
        for deal in self:
            if deal.remain_qty and deal.qty and deal.remain_qty > deal.qty + 1e-6:
                raise UserError(_('期末库存数量不能超过本单转让数量。'))

    @api.constrains('seller_company_id', 'buyer_company_id')
    def _check_two_companies(self):
        for deal in self:
            if deal.seller_company_id == deal.buyer_company_id:
                raise UserError(_('内部交易的买卖双方不能是同一个主体。'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('pgt.intercompany.deal') or '/'
        return super().create(vals_list)

    def _journal(self, company, move_type):
        journal = self.env['account.journal'].with_company(company).search(
            [('type', '=', 'sale' if move_type == 'out_invoice' else 'purchase'),
             ('company_id', '=', company.id)], limit=1)
        if not journal:
            raise UserError(_(
                '主体「%s」没有%s日记账，先在会计设置里建一个。',
                company.name, '销售' if move_type == 'out_invoice' else '采购'))
        return journal

    def _line_account(self, company, journal, move_type):
        """科目必须按目标主体上下文取。

        踩过：在主公司上下文里 search，拿到的是主公司的科目；换主体建票时
        Odoo 会把它清空，发票行没有科目、合并成本直接算成 0。
        """
        account_types = ('income', 'income_other') if move_type == 'out_invoice' \
            else ('expense_direct_cost', 'expense')
        Account = self.env['account.account'].with_company(company)
        account = Account.search([
            ('company_ids', 'in', company.id),
            ('account_type', 'in', account_types),
        ], limit=1)
        if account:
            return account
        if journal.default_account_id and journal.default_account_id.company_ids.filtered(
                lambda c: c == company):
            return journal.default_account_id
        raise UserError(_('主体「%s」没有%s类科目，先加载科目表。', company.name,
                          '收入' if move_type == 'out_invoice' else '成本'))

    def _prepare_move_vals(self, company, move_type):
        self.ensure_one()
        journal = self._journal(company, move_type)
        partner = (self.buyer_company_id if company == self.seller_company_id
                   else self.seller_company_id).partner_id
        return {
            'move_type': move_type,
            'company_id': company.id,
            'journal_id': journal.id,
            'partner_id': partner.id,
            'currency_id': self.trade_currency_id.id,
            'invoice_date': self.date,
            'date': self.date,
            'ref': self.name,
            'intercompany_deal_id': self.id,
            'invoice_line_ids': [(0, 0, {
                'name': _('内部交易 %(deal)s', deal=self.name),
                'quantity': 1.0,
                'price_unit': self.amount,
                'account_id': self._line_account(company, journal, move_type).id,
            })],
        }

    def action_create_moves(self):
        """两侧发票一次生成。已生成的一侧不重建，避免覆盖已过账凭证。"""
        for deal in self:
            if deal.state == 'cancel':
                raise UserError(_('已取消的对开单不能再生成发票。'))
            if not deal.seller_move_id:
                deal.seller_move_id = self.env['account.move'].with_company(
                    deal.seller_company_id).create(
                        deal._prepare_move_vals(deal.seller_company_id, 'out_invoice'))
            if not deal.purchase_move_id:
                deal.purchase_move_id = self.env['account.move'].with_company(
                    deal.buyer_company_id).create(
                        deal._prepare_move_vals(deal.buyer_company_id, 'in_invoice'))
        return True

    def action_post(self):
        """先补齐再一起过账：只过一侧会让内部往来长期挂单边。"""
        for deal in self:
            if not (deal.seller_move_id and deal.purchase_move_id):
                deal.action_create_moves()
            for move in (deal.seller_move_id, deal.purchase_move_id):
                if move.state == 'draft':
                    move.action_post()
            deal.state = 'posted'
        return True

    def action_cancel(self):
        for deal in self:
            posted = (deal.seller_move_id | deal.purchase_move_id).filtered(
                lambda m: m.state == 'posted')
            if posted:
                raise UserError(_('已过账的对开单不能取消，请先冲红发票。'))
            deal.state = 'cancel'
        return True

    def action_view_moves(self):
        self.ensure_one()
        moves = self.seller_move_id | self.purchase_move_id
        return {
            'type': 'ir.actions.act_window',
            'name': _('对开发票'),
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [('id', 'in', moves.ids)],
        }


class AccountMove(models.Model):
    _inherit = 'account.move'

    intercompany_deal_id = fields.Many2one(
        'pgt.intercompany.deal', '内部对开单', readonly=True, copy=False, index=True)
