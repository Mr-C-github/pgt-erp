import base64
import csv
import io

from odoo import _, api, fields, models
from odoo.exceptions import UserError

# 银行导出文件的列名各家不同，这里给出常见别名，按顺序取第一个命中的列。
_COLUMN_ALIASES = {
    'date': ('date', '交易日期', '记账日期', '日期'),
    'label': ('label', '摘要', '交易摘要', '用途', 'payment_ref'),
    'amount': ('amount', '金额', '交易金额', '发生额'),
    'partner': ('partner', '对方户名', '对方账户名', '收付方'),
    'ref': ('ref', '流水号', '交易流水号', '凭证号'),
}


class PgtBankImport(models.TransientModel):
    _name = 'pgt.bank.import'
    _description = '银行流水导入'

    journal_id = fields.Many2one('account.journal', '银行日记账', required=True,
                                 domain=[('type', '=', 'bank')])
    attachment = fields.Binary('CSV 文件', required=True)
    filename = fields.Char('文件名')
    delimiter = fields.Char('分隔符', default=',', required=True)
    skip_duplicates = fields.Boolean('跳过重复流水', default=True,
                                     help='同日记账下「日期 + 金额 + 摘要」已存在则跳过')

    def _read_rows(self):
        try:
            raw = base64.b64decode(self.attachment).decode('utf-8-sig')
        except UnicodeDecodeError:
            raise UserError(_('文件不是 UTF-8 编码，请另存为 UTF-8 CSV 后再导入。'))
        reader = csv.DictReader(io.StringIO(raw), delimiter=self.delimiter or ',')
        if not reader.fieldnames:
            raise UserError(_('CSV 为空或没有表头。'))
        return list(reader), reader.fieldnames

    @api.model
    def _pick(self, row, key):
        for alias in _COLUMN_ALIASES[key]:
            if alias in row and row[alias] not in (None, ''):
                return row[alias].strip()
        return ''

    def action_import(self):
        self.ensure_one()
        rows, headers = self._read_rows()
        missing = [k for k in ('date', 'amount') if not any(a in headers for a in _COLUMN_ALIASES[k])]
        if missing:
            raise UserError(_('CSV 缺少必需列：%s') % '、'.join(
                _COLUMN_ALIASES[k][0] for k in missing))
        Line = self.env['account.bank.statement.line']
        created = skipped = failed = 0
        for row in rows:
            label = self._pick(row, 'label') or _('银行流水导入')
            try:
                amount = float(self._pick(row, 'amount').replace(',', ''))
                line_date = fields.Date.to_date(self._pick(row, 'date'))
            except (ValueError, TypeError):
                failed += 1
                continue
            if not line_date:
                failed += 1
                continue
            if self.skip_duplicates and Line.search_count([
                ('journal_id', '=', self.journal_id.id),
                ('date', '=', line_date),
                ('amount', '=', amount),
                ('payment_ref', '=', label),
            ]):
                skipped += 1
                continue
            vals = {
                'journal_id': self.journal_id.id,
                'date': line_date,
                'amount': amount,
                'payment_ref': label,
            }
            ref = self._pick(row, 'ref')
            if ref:
                vals['ref'] = ref
            partner_name = self._pick(row, 'partner')
            if partner_name:
                partner = self.env['res.partner'].search([('name', '=', partner_name)], limit=1)
                if not partner:
                    partner = self.env['res.partner'].create({'name': partner_name})
                vals['partner_id'] = partner.id
            Line.create(vals)
            created += 1
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('银行流水导入完成'),
                'message': _('新增 %(c)s 条，跳过重复 %(s)s 条，失败 %(f)s 条。',
                             c=created, s=skipped, f=failed),
                'type': 'warning' if failed else 'success',
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
