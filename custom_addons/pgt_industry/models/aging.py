from datetime import date

from odoo import api, fields, models

# 库龄分档（天）—— 改这里就能改看板口径，不要散落在视图里
AGING_BUCKETS = [
    (0, 30, '0-30 天'),
    (31, 60, '31-60 天'),
    (61, 90, '61-90 天'),
    (91, 180, '91-180 天'),
    (181, 99999, '180 天以上'),
]


class StockQuant(models.Model):
    """给库存量补库龄字段，支撑「库存是资产还是负债」的判断。

    芯片价格波动大，库龄是呆滞和跌价准备的第一手依据。
    社区版 Reporting 里只有 Stock / Locations / Moves，没有库龄。
    """

    _inherit = 'stock.quant'

    age_days = fields.Integer('库龄（天）', compute='_compute_age_days', search='_search_age_days')
    aging_bucket = fields.Selection(
        [(str(i), label) for i, (_, _, label) in enumerate(AGING_BUCKETS)],
        '库龄区间', compute='_compute_age_days', search='_search_aging_bucket')
    stock_value = fields.Monetary('库存金额', compute='_compute_stock_value', store=True,
                                  currency_field='currency_id', aggregator='sum')
    currency_id = fields.Many2one(related='company_id.currency_id')

    @api.depends('in_date')
    def _compute_age_days(self):
        today = date.today()
        for q in self:
            if q.in_date:
                days = (today - q.in_date.date()).days if hasattr(q.in_date, 'date') else 0
                q.age_days = max(days, 0)
            else:
                q.age_days = 0
            bucket = str(len(AGING_BUCKETS) - 1)
            for i, (lo, hi, _label) in enumerate(AGING_BUCKETS):
                if lo <= q.age_days <= hi:
                    bucket = str(i)
                    break
            q.aging_bucket = bucket

    def _search_age_days(self, operator, value):
        # 库龄是算出来的，按日期边界反推搜索条件
        from datetime import timedelta
        today = date.today()
        if operator in ('>', '>='):
            cutoff = today - timedelta(days=int(value))
            return [('in_date', '<', cutoff)]
        if operator in ('<', '<='):
            cutoff = today - timedelta(days=int(value))
            return [('in_date', '>', cutoff)]
        if operator == '=':
            cutoff = today - timedelta(days=int(value))
            return [('in_date', '>=', cutoff), ('in_date', '<=', cutoff)]
        return []

    def _search_aging_bucket(self, operator, value):
        from datetime import timedelta
        if operator != '=':
            return []
        idx = int(value)
        lo, hi, _ = AGING_BUCKETS[idx]
        today = date.today()
        return [
            ('in_date', '<=', today - timedelta(days=lo)),
            ('in_date', '>', today - timedelta(days=hi + 1)),
        ]

    @api.depends('quantity', 'product_id.standard_price')
    def _compute_stock_value(self):
        for q in self:
            q.stock_value = q.quantity * (q.product_id.standard_price or 0.0)
