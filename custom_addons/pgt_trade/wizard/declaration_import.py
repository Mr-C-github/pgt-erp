import base64
import csv
import io

from odoo import api, fields, models
from odoo.exceptions import UserError

COLUMNS = ('报关单号', '申报日期', '品名', 'HS编码', '数量', '单价', '批次')


class PgtDeclarationImport(models.TransientModel):
    """报关单批量导入：一行一条报关明细，按报关单号聚合。

    只做「把表格变成单据」，不猜列名、不做单位换算——列名对不上直接报错，
    避免把错列的金额静默写进台账。
    """

    _name = 'pgt.declaration.import'
    _description = '报关单 CSV 导入'

    csv_file = fields.Binary('CSV 文件', required=True)
    filename = fields.Char()
    delimiter = fields.Char('分隔符', default=',', required=True)
    route = fields.Selection([
        ('a_self', 'A · 自营退税'),
        ('b_agent', 'B · 综服代理'),
    ], '退税路线', default='a_self', required=True)
    agent_id = fields.Many2one('res.partner', '外贸综服', help='B 路线必填')
    partner_id = fields.Many2one('res.partner', '外商 / 客户', required=True)
    result_note = fields.Text('导入结果', readonly=True)
    done = fields.Boolean('已导入', readonly=True)

    @api.model
    def _default_agent(self):
        return False

    def action_import(self):
        self.ensure_one()
        if self.route == 'b_agent' and not self.agent_id:
            raise UserError('B 路线必须指定外贸综服。')
        rows = self._read_rows()
        grouped = {}
        for row in rows:
            grouped.setdefault(row['报关单号'], []).append(row)

        Declaration = self.env['pgt.export.declaration']
        created = Declaration
        for name, items in grouped.items():
            decl = Declaration.create({
                'name': name,
                'partner_id': self.partner_id.id,
                'route': self.route,
                'agent_id': self.agent_id.id or False,
                'date': items[0]['申报日期'],
                'line_ids': [(0, 0, {
                    'product_name': it['品名'],
                    'hs_code': it['HS编码'],
                    'qty': it['数量'],
                    'price_unit': it['单价'],
                    'lot_ref': it['批次'],
                }) for it in items],
            })
            created |= decl

        self.write({
            'done': True,
            'result_note': '导入 %s 张报关单、%s 行明细：\n%s' % (
                len(created), len(rows), '\n'.join(created.mapped('name'))),
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'pgt.export.declaration',
            'view_mode': 'list,form',
            'domain': [('id', 'in', created.ids)],
            'target': 'current',
        }

    def _read_rows(self):
        """解析 CSV 并校验列名与数值，任何一行不合格都不落库。"""
        raw = base64.b64decode(self.csv_file)
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            raise UserError('文件不是 UTF-8 编码，请另存为 UTF-8 CSV。')
        reader = csv.DictReader(io.StringIO(text), delimiter=self.delimiter or ',')
        missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise UserError('缺少列：%s' % '、'.join(missing))

        rows = []
        for idx, record in enumerate(reader, start=2):
            name = (record.get('报关单号') or '').strip()
            if not name:
                raise UserError('第 %s 行缺少报关单号。' % idx)
            try:
                qty = float(record.get('数量') or 0)
                price = float(record.get('单价') or 0)
            except ValueError:
                raise UserError('第 %s 行的数量或单价不是数字。' % idx)
            if qty <= 0 or price <= 0:
                raise UserError('第 %s 行的数量与单价必须大于 0。' % idx)
            rows.append({
                '报关单号': name,
                '申报日期': (record.get('申报日期') or '').strip() or fields.Date.context_today(self),
                '品名': (record.get('品名') or '').strip(),
                'HS编码': (record.get('HS编码') or '').strip(),
                '数量': qty,
                '单价': price,
                '批次': (record.get('批次') or '').strip(),
            })
        if not rows:
            raise UserError('CSV 里没有数据行。')
        for row in rows:
            if not row['品名'] or not row['HS编码']:
                raise UserError('报关单 %s 有明细缺品名或 HS 编码。' % row['报关单号'])
        return rows
