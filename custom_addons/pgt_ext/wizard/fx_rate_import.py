import base64
import csv
import io

from odoo import _, fields, models
from odoo.exceptions import UserError


class PgtFxRateImport(models.TransientModel):
    """汇率中间价导入。

    银行/外汇局公布的中间价是「100 外币 = X 人民币」，而 Odoo 的 res.currency.rate
    存的是「1 本位币 = rate 外币」，所以写入前必须换算：rate = 100 / 中间价。
    直接写中间价会让折算结果差两个数量级。
    """

    _name = 'pgt.fx.rate.import'
    _description = '汇率中间价导入'

    attachment = fields.Binary('CSV 文件', required=True)
    filename = fields.Char('文件名')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)
    overwrite = fields.Boolean('覆盖同日汇率', default=True)

    def action_import(self):
        self.ensure_one()
        try:
            raw = base64.b64decode(self.attachment).decode('utf-8-sig')
        except UnicodeDecodeError:
            raise UserError(_('文件不是 UTF-8 编码，请另存为 UTF-8 CSV 后再导入。'))
        reader = csv.DictReader(io.StringIO(raw))
        headers = reader.fieldnames or []
        date_col = next((h for h in ('date', '日期') if h in headers), None)
        cur_col = next((h for h in ('currency', '币种', '货币') if h in headers), None)
        rate_col = next((h for h in ('central_rate', '中间价', '100外币折人民币') if h in headers), None)
        if not all((date_col, cur_col, rate_col)):
            raise UserError(_('CSV 需要 date / currency / central_rate 三列（或中文列名 日期 / 币种 / 中间价）。'))
        Rate = self.env['res.currency.rate']
        created = updated = failed = 0
        for row in reader:
            try:
                rate_date = fields.Date.to_date(row[date_col])
                currency = self.env['res.currency'].search([('name', '=', row[cur_col].strip())], limit=1)
                central = float(row[rate_col])
            except (ValueError, TypeError):
                failed += 1
                continue
            if not (rate_date and currency and central > 0):
                failed += 1
                continue
            vals = {
                'currency_id': currency.id,
                'name': rate_date,
                'rate': 100.0 / central,
                'company_id': self.company_id.id,
            }
            existing = Rate.search([
                ('currency_id', '=', currency.id),
                ('name', '=', rate_date),
                ('company_id', '=', self.company_id.id),
            ], limit=1)
            if existing:
                if self.overwrite:
                    existing.write({'rate': vals['rate']})
                    updated += 1
                continue
            Rate.create(vals)
            created += 1
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('汇率导入完成'),
                'message': _('新增 %(c)s 条，覆盖 %(u)s 条，失败 %(f)s 条。', c=created, u=updated, f=failed),
                'type': 'warning' if failed else 'success',
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
