from odoo import api, fields, models


class PgtTaxRate(models.Model):
    """退税率表。

    政策调整只改这张表的数据，不改代码 —— 这是退税自研最关键的一条设计约束：
    退税率随 HS 编码与生效期变化，写死在代码里每次政策变动都要改代码上线。
    """

    _name = 'pgt.tax.rate'
    _description = '出口退税率表'
    _order = 'code, date_from desc'
    _rec_name = 'code'

    code = fields.Char('商品编码 / HS Code', required=True, index=True)
    name = fields.Char('商品名称', required=True)
    rate = fields.Float('退税率 %', digits=(5, 2), required=True, help='例如 13 表示 13%')
    date_from = fields.Date('生效日期', required=True, default=fields.Date.context_today)
    date_to = fields.Date('失效日期', help='留空表示长期有效')
    note = fields.Text('备注')
    active = fields.Boolean('启用', default=True)

    @api.model
    def rate_for(self, hs_code, on_date=None):
        """按 HS 编码 + 日期取退税率，命中不到返回 0。"""
        if not hs_code:
            return 0.0
        on_date = on_date or fields.Date.context_today(self)
        rec = self.search([
            ('code', '=', hs_code),
            ('date_from', '<=', on_date),
            '|', ('date_to', '=', False), ('date_to', '>=', on_date),
        ], order='date_from desc', limit=1)
        return rec.rate if rec else 0.0
