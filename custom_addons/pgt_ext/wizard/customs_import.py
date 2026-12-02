import base64
import csv
import io

from odoo import _, fields, models
from odoo.exceptions import UserError


class PgtCustomsImport(models.TransientModel):
    """单一窗口回执导入：按报关单号匹配，回写放行状态。"""

    _name = 'pgt.customs.import'
    _description = '单一窗口回执导入'

    attachment = fields.Binary('CSV 文件', required=True)
    filename = fields.Char('文件名')

    _STATUS_MAP = {
        'accepted': 'accepted', '已受理': 'accepted',
        'released': 'released', '已放行': 'released', '放行': 'released',
        'inspecting': 'inspecting', '查验中': 'inspecting', '查验': 'inspecting',
        'held': 'held', '查验扣货': 'held', '扣货': 'held',
        'rejected': 'rejected', '退单': 'rejected',
    }

    def action_import(self):
        self.ensure_one()
        try:
            raw = base64.b64decode(self.attachment).decode('utf-8-sig')
        except UnicodeDecodeError:
            raise UserError(_('文件不是 UTF-8 编码，请另存为 UTF-8 CSV 后再导入。'))
        reader = csv.DictReader(io.StringIO(raw))
        headers = reader.fieldnames or []
        cols = {}
        for key, aliases in {
            'declaration': ('declaration', '报关单号', '报关单'),
            'receipt_no': ('receipt_no', '回执编号'),
            'date': ('date', '回执日期', '日期'),
            'status': ('status', '回执状态', '状态'),
            'note': ('note', '说明', '备注'),
        }.items():
            cols[key] = next((h for h in aliases if h in headers), None)
        if not all((cols['declaration'], cols['receipt_no'], cols['status'])):
            raise UserError(_('CSV 需要报关单号 / 回执编号 / 回执状态三列。'))
        created = unmatched = failed = 0
        for row in reader:
            decl = self.env['pgt.export.declaration'].search(
                [('name', '=', (row.get(cols['declaration']) or '').strip())], limit=1)
            status = self._STATUS_MAP.get((row.get(cols['status']) or '').strip())
            receipt_no = (row.get(cols['receipt_no']) or '').strip()
            if not decl or not status or not receipt_no:
                unmatched += 1
                continue
            if self.env['pgt.customs.receipt'].search_count([('receipt_no', '=', receipt_no)]):
                failed += 1
                continue
            self.env['pgt.customs.receipt'].create({
                'declaration_id': decl.id,
                'receipt_no': receipt_no,
                'receipt_date': fields.Date.to_date(row.get(cols['date'])) if cols['date'] else fields.Date.context_today(self),
                'status': status,
                'amount': decl.declaration_amount,
                'note': (row.get(cols['note']) or '').strip() if cols['note'] else False,
            })
            created += 1
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('回执导入完成'),
                'message': _('新增 %(c)s 条，未匹配 / 状态无效 %(u)s 条，重复 %(f)s 条。',
                             c=created, u=unmatched, f=failed),
                'type': 'warning' if (unmatched or failed) else 'success',
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
