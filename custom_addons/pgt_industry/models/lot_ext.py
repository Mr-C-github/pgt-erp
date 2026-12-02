from datetime import date, timedelta

from odoo import api, fields, models


class StockLot(models.Model):
    """给批次补 DateCode 与有效期语义。

    社区版没有 stock_expiry，因此有效期需要自建。
    行业规则：芯片以「生产批次码」标识，DateCode 决定客户是否接受，
    有效期 = DateCode 对应的周 + 产品保质期天数。
    """

    _inherit = 'stock.lot'

    date_code = fields.Char('DateCode', index=True,
                            help='原厂批次码，例如 2408 表示 2024 年第 8 周')
    expiry_date = fields.Date('有效期至', index=True,
                              help='可留空，用「按 DateCode 推算」按钮自动填充')
    days_to_expiry = fields.Integer('距过期天数', compute='_compute_expiry_state')
    is_expired = fields.Boolean('已过期', compute='_compute_expiry_state')

    @api.depends('expiry_date')
    def _compute_expiry_state(self):
        # 非存储：日期每天在变，存下来会过期且需要定时刷新。
        today = date.today()
        for lot in self:
            if lot.expiry_date:
                lot.days_to_expiry = (lot.expiry_date - today).days
                lot.is_expired = lot.expiry_date < today
            else:
                lot.days_to_expiry = 0
                lot.is_expired = False

    def action_compute_expiry(self):
        """按 DateCode + 产品保质期推算有效期。解析不出来就跳过，不猜。"""
        for lot in self:
            shelf = lot.product_id.shelf_life_days
            if not (lot.date_code and shelf):
                continue
            exp = self._expiry_from_date_code(lot.date_code, shelf)
            if exp:
                lot.expiry_date = exp

    @api.model
    def _expiry_from_date_code(self, date_code, shelf_life_days):
        """DateCode(YYWW) + 保质期天数 -> 有效期；无法解析返回 False。"""
        code = (date_code or '').strip()
        if len(code) != 4 or not code.isdigit():
            return False
        yy, ww = int(code[:2]), int(code[2:])
        if not 1 <= ww <= 53:
            return False
        base = date(2000 + yy, 1, 1) + timedelta(weeks=ww - 1)
        return base + timedelta(days=int(shelf_life_days or 0))


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    shelf_life_days = fields.Integer('保质期（天）',
                                     help='用于从 DateCode 推算批次有效期，例如 730 表示两年')


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    iqc_order_ids = fields.One2many('pgt.iqc.order', 'picking_id', '质检单')
    iqc_state = fields.Selection([
        ('none', '无需质检'),
        ('pending', '待质检'),
        ('passed', '已通过'),
        ('failed', '未通过'),
    ], '质检状态', compute='_compute_iqc_state')

    @api.depends('iqc_order_ids.state')
    def _compute_iqc_state(self):
        for rec in self:
            orders = rec.iqc_order_ids
            if not orders:
                rec.iqc_state = 'none'
            elif any(o.state == 'failed' for o in orders):
                rec.iqc_state = 'failed'
            elif all(o.state == 'passed' for o in orders):
                rec.iqc_state = 'passed'
            else:
                rec.iqc_state = 'pending'
