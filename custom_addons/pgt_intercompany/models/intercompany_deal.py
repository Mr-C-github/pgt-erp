"""内部购销对开单：一张单同时约束两侧的发票，金额与币种只允许有一个口径。

为什么不让两张发票各自手工录：实测两侧按各自汇率折算后必然差几分钱，
对账时会被当成差错反复追查。这里把「贸易币种 + 金额」定死，两张发票都用它。
"""

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PgtIntercompanyDeal(models.Model):
    _name = 'pgt.intercompany.deal'
    _description = '内部购销对开单'
    _inherit = ['mail.thread', 'pgt.role.guard']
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
    line_ids = fields.One2many(
        'pgt.intercompany.deal.line', 'deal_id', '货物明细',
        help='填了明细才会生成仓库调拨；只做票据的对开单可以留空')
    from_warehouse_id = fields.Many2one('stock.warehouse', '发货仓')
    to_warehouse_id = fields.Many2one('stock.warehouse', '收货仓')
    picking_id = fields.Many2one('stock.picking', '出库调拨', readonly=True, copy=False)
    picking_in_id = fields.Many2one('stock.picking', '入库调拨', readonly=True, copy=False)
    picking_state = fields.Selection(
        related='picking_id.state', string='出库状态', readonly=True)
    picking_in_state = fields.Selection(
        related='picking_in_id.state', string='入库状态', readonly=True)
    stock_note = fields.Char('调拨说明', readonly=True, copy=False,
                             help='库存不足或未配置仓库时的提示')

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

    @api.onchange('seller_company_id', 'buyer_company_id')
    def _onchange_warehouses(self):
        for deal in self:
            if deal.seller_company_id:
                deal.from_warehouse_id = self.env['stock.warehouse'].search(
                    [('company_id', '=', deal.seller_company_id.id)], limit=1)
            if deal.buyer_company_id:
                deal.to_warehouse_id = self.env['stock.warehouse'].search(
                    [('company_id', '=', deal.buyer_company_id.id)], limit=1)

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

    def _stock_shortages(self, from_wh):
        """发货仓可用量是否够发。Odoo 默认允许负库存，不拦这一步会静默发成负数。"""
        Quant = self.env['stock.quant']
        shortages = []
        for line in self.line_ids:
            if not from_wh.lot_stock_id:
                continue
            available = Quant._get_available_quantity(
                line.product_id, from_wh.lot_stock_id,
                lot_id=line.lot_id or None, strict=False)
            if available < line.qty:
                shortages.append(_('%s 需 %g 有 %g',
                                   line.product_id.display_name, line.qty, available))
        return shortages

    def _transit_location(self):
        """共享的在途库位：跨主体调拨必须经它，Odoo 不允许单据直接跨公司库位。

        company_id 必须为空（全主体共享），否则仍然报 company crossover。
        """
        Location = self.env['stock.location'].sudo()
        location = Location.search([
            ('usage', '=', 'transit'),
            ('company_id', '=', False),
            ('name', '=', '集团内部在途'),
        ], limit=1)
        if not location:
            location = Location.create({
                'name': '集团内部在途',
                'usage': 'transit',
                'company_id': False,
            })
        return location

    def _lot_for_company(self, lot, company):
        """批次是「按公司」存的：跨主体调拨时，收货方要有同名的自有批次。

        芯片行业批次号就是 DateCode，两边必须同名；有效期等属性一并带过去，
        否则香港侧看到的批次没有保质期，临期预警会失效。
        """
        if not lot or lot.company_id == company:
            return lot
        Lot = self.env['stock.lot'].sudo()
        target = Lot.search([
            ('name', '=', lot.name),
            ('product_id', '=', lot.product_id.id),
            ('company_id', '=', company.id),
        ], limit=1)
        if target:
            return target
        vals = {'name': lot.name, 'product_id': lot.product_id.id, 'company_id': company.id}
        for fname in ('expiration_date', 'use_date', 'removal_date', 'alert_date', 'ref'):
            if fname in lot._fields and lot[fname]:
                vals[fname] = lot[fname]
        return Lot.create(vals)

    def _make_picking(self, company, picking_type, src, dest, partner):
        picking = self.env['stock.picking'].with_company(company).create({
            'picking_type_id': picking_type.id,
            'company_id': company.id,
            'location_id': src.id,
            'location_dest_id': dest.id,
            'partner_id': partner.id,
            'origin': self.name,
            'move_ids': [(0, 0, {
                'product_id': line.product_id.id,
                'product_uom_qty': line.qty,
                'product_uom': line.product_id.uom_id.id,
                'location_id': src.id,
                'location_dest_id': dest.id,
                'description_picking': line.product_id.display_name,
            }) for line in self.line_ids],
        })
        picking.action_confirm()
        picking.action_assign()
        lots = {line.product_id: self._lot_for_company(line.lot_id, company)
                for line in self.line_ids if line.lot_id}
        for move in picking.move_ids:
            lot = lots.get(move.product_id)
            if lot:
                # 批次追踪的产品：数量与批次必须一起给，只给数量会被拦
                move.move_line_ids.unlink()
                self.env['stock.move.line'].with_company(picking.company_id).create({
                    'move_id': move.id,
                    'picking_id': picking.id,
                    'product_id': move.product_id.id,
                    'product_uom_id': move.product_uom.id,
                    'quantity': move.product_uom_qty,
                    'lot_id': lot.id,
                    'location_id': move.location_id.id,
                    'location_dest_id': move.location_dest_id.id,
                })
            else:
                move.quantity = move.product_uom_qty
                move.picked = True
        picking.move_ids.picked = True
        return picking

    def _create_picking(self):
        """两段调拨：境内仓 → 在途（境内主体），在途 → 离岸仓（离岸主体）。

        库存不足时不硬过账——留待处理的调拨单并在单据上写明原因，
        比让会计去查「凭证过了货为什么没动」省事得多。
        """
        self.ensure_one()
        if not self.line_ids:
            return
        seller = self.seller_company_id
        buyer = self.buyer_company_id
        Warehouse = self.env['stock.warehouse']
        from_wh = self.from_warehouse_id or Warehouse.with_company(seller).search(
            [('company_id', '=', seller.id)], limit=1)
        to_wh = self.to_warehouse_id or Warehouse.search(
            [('company_id', '=', buyer.id)], limit=1)
        if not (from_wh and to_wh and from_wh.lot_stock_id and to_wh.lot_stock_id):
            self.stock_note = _('缺发货仓或收货仓，未生成调拨')
            return

        # 产品主数据必须全主体共享；只挂在某个主体下的产品，另一侧建不了调拨
        locked = [line.product_id.display_name for line in self.line_ids
                  if line.product_id.company_id
                  and line.product_id.company_id != buyer]
        if locked:
            self.stock_note = _('产品仅限境内主体使用，需改为共享主数据：%s',
                                ', '.join(locked[:3]))
            return

        shortages = self._stock_shortages(from_wh)
        if shortages:
            # 不许发成负库存：先把两段调拨建出来挂着，库存补齐后用「重试调拨」过
            self.stock_note = _('库存不足，调拨待处理：%s', '；'.join(shortages[:3]))
        else:
            self.stock_note = False

        transit = self._transit_location()
        notes = []
        for company, src, dest, field in (
                (seller, from_wh.lot_stock_id, transit, 'picking_id'),
                (buyer, transit, to_wh.lot_stock_id, 'picking_in_id')):
            picking_type = self.env['stock.picking.type'].with_company(company).search(
                [('code', '=', 'internal'), ('company_id', '=', company.id)], limit=1)
            if not picking_type:
                notes.append(_('%s 没有内部调拨类型', company.name))
                continue
            partner = (buyer if company == seller else seller).partner_id
            picking = self._make_picking(company, picking_type, src, dest, partner)
            self[field] = picking
            if shortages:
                continue
            try:
                picking.button_validate()
            except Exception as exc:  # noqa: BLE001
                notes.append(_('%s 调拨未完成：%s', company.name, str(exc)[:100]))
        if notes:
            self.stock_note = ' / '.join(notes)[:250]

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
        """先补齐再一起过账：只过一侧会让内部往来长期挂单边。

        这一步同时产生两张凭证和两段调拨，越权执行等于让别人替你动两家主体的账。
        """
        self._pgt_require('finance', _('过账内部对开单'))
        for deal in self:
            if not (deal.seller_move_id and deal.purchase_move_id):
                deal.action_create_moves()
            for move in (deal.seller_move_id, deal.purchase_move_id):
                if move.state == 'draft':
                    move.action_post()
            if deal.line_ids and not (deal.picking_id and deal.picking_in_id):
                deal._create_picking()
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

    def action_retry_picking(self):
        """补齐库存或改完主数据后重试：只补未完成的调拨，不重建已完成的。"""
        self._pgt_require('stock_or_finance', _('重试内部调拨'))
        for deal in self:
            if not deal.line_ids:
                continue
            from_wh = deal.from_warehouse_id or self.env['stock.warehouse'].search(
                [('company_id', '=', deal.seller_company_id.id)], limit=1)
            shortages = deal._stock_shortages(from_wh) if from_wh else []
            if shortages:
                deal.stock_note = _('库存仍不足：%s', '；'.join(shortages[:3]))
                continue
            pending = (deal.picking_id | deal.picking_in_id).filtered(
                lambda p: p.state not in ('done', 'cancel'))
            if pending:
                for picking in pending:
                    for move in picking.move_ids:
                        if not move.move_line_ids:
                            move.quantity = move.product_uom_qty
                            move.picked = True
                    try:
                        picking.button_validate()
                    except Exception as exc:  # noqa: BLE001
                        deal.stock_note = str(exc)[:250]
                        continue
                deal.stock_note = False if all(
                    p.state == 'done' for p in (deal.picking_id | deal.picking_in_id)) else deal.stock_note
            elif not (deal.picking_id and deal.picking_in_id):
                deal._create_picking()
        return True

    def action_view_picking(self):
        self.ensure_one()
        pickings = self.picking_id | self.picking_in_id
        return {
            'type': 'ir.actions.act_window',
            'name': _('内部调拨单'),
            'res_model': 'stock.picking',
            'view_mode': 'list,form',
            'domain': [('id', 'in', pickings.ids)],
        }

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


class PgtIntercompanyDealLine(models.Model):
    _name = 'pgt.intercompany.deal.line'
    _description = '内部对开货物明细'

    deal_id = fields.Many2one('pgt.intercompany.deal', required=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', '产品', required=True)
    qty = fields.Float('数量', default=1.0, digits='Product Unit of Measure', required=True)
    price_unit = fields.Float('内部单价', digits='Product Price')
    currency_id = fields.Many2one(related='deal_id.trade_currency_id')
    subtotal = fields.Monetary('小计', compute='_compute_subtotal', store=True,
                               currency_field='currency_id')
    product_uom_id = fields.Many2one(related='product_id.uom_id', string='单位')
    lot_id = fields.Many2one(
        'stock.lot', '批次/序列号', domain="[('product_id', '=', product_id)]",
        help='批次追踪的产品必须指定，否则调拨无法过账')

    _qty_positive = models.Constraint(
        'CHECK(qty > 0)', '明细数量必须大于 0')

    @api.depends('qty', 'price_unit')
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.qty * line.price_unit


class AccountMove(models.Model):
    _inherit = 'account.move'

    intercompany_deal_id = fields.Many2one(
        'pgt.intercompany.deal', '内部对开单', readonly=True, copy=False, index=True)
