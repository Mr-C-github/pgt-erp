import base64
import csv
import io

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PgtCnInvoice(models.Model):
    """数电票开票池：内部登记待开票 → 登记 20 位号码 → 归档。

    真正开票仍由电子税务局 / 服务商完成，这里管的是「该开哪几张、开了没、号码对不对」，
    并提供开票池 CSV 交给开票工具，避免再手工抄 Excel。
    """

    _name = 'pgt.cn.invoice'
    _description = '数电票开票池'
    _inherit = ['mail.thread']
    _order = 'create_date desc, id desc'

    company_id = fields.Many2one(
        'res.company', '公司', required=True, index=True,
        default=lambda self: self.env.company)
    name = fields.Char('流水号', default='/', copy=False, readonly=True)
    move_id = fields.Many2one('account.move', '客户发票', domain=[('move_type', '=', 'out_invoice')])
    partner_id = fields.Many2one('res.partner', '购方', required=True)
    invoice_type = fields.Selection([
        ('blue', '蓝字发票'),
        ('red', '红字发票'),
    ], '票种', default='blue', required=True)
    amount = fields.Monetary('不含税金额', currency_field='currency_id', required=True)
    tax_amount = fields.Monetary('税额', currency_field='currency_id')
    total_amount = fields.Monetary('价税合计', compute='_compute_total', store=True, currency_field='currency_id')
    currency_id = fields.Many2one('res.currency', default=lambda self: self.env.company.currency_id)
    invoice_no = fields.Char('数电票号码', size=20, tracking=True, index=True)
    issue_date = fields.Date('开票日期', tracking=True)
    tax_rate = fields.Float('税率(%)', default=13.0)
    state = fields.Selection([
        ('draft', '待开票'),
        ('issued', '已开票'),
        ('void', '已作废'),
    ], '状态', default='draft', tracking=True, copy=False)
    note = fields.Text('备注')

    _invoice_no_uniq = models.Constraint('unique (invoice_no)', '数电票号码不能重复')

    @api.depends('amount', 'tax_amount')
    def _compute_total(self):
        for rec in self:
            rec.total_amount = rec.amount + rec.tax_amount

    @api.onchange('move_id')
    def _onchange_move_id(self):
        if not self.move_id:
            return
        move = self.move_id
        self.partner_id = move.partner_id
        self.currency_id = move.currency_id
        self.amount = move.amount_untaxed
        self.tax_amount = move.amount_tax

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('pgt.cn.invoice') or '/'
        return super().create(vals_list)

    @api.constrains('invoice_no')
    def _check_invoice_no(self):
        for rec in self:
            if rec.invoice_no and (len(rec.invoice_no) != 20 or not rec.invoice_no.isdigit()):
                raise UserError(_('数电票号码必须是 20 位数字，当前为「%s」。') % rec.invoice_no)

    def action_issue(self):
        for rec in self:
            if not rec.invoice_no:
                raise UserError(_('请先填写 20 位数电票号码再标记开票。'))
            rec.write({'state': 'issued', 'issue_date': rec.issue_date or fields.Date.context_today(rec)})

    def action_void(self):
        self.write({'state': 'void'})

    def action_reset(self):
        self.write({'state': 'draft'})

    def action_export_pool(self):
        """导出待开票池 CSV，交给开票工具或服务商批量开具。"""
        records = self.search([('state', '=', 'draft')], order='id')
        buf = io.StringIO()
        buf.write('\ufeff')
        writer = csv.writer(buf)
        writer.writerow(['流水号', '购方名称', '购方税号', '票种', '不含税金额', '税额', '价税合计', '税率(%)', '备注'])
        for rec in records:
            writer.writerow([
                rec.name,
                rec.partner_id.display_name,
                rec.partner_id.vat or '',
                rec.invoice_type,
                '%.2f' % rec.amount,
                '%.2f' % rec.tax_amount,
                '%.2f' % rec.total_amount,
                rec.tax_rate,
                rec.note or '',
            ])
        attachment = self.env['ir.attachment'].create({
            'name': '数电票开票池.csv',
            'datas': base64.b64encode(buf.getvalue().encode('utf-8')),
            'mimetype': 'text/csv',
        })
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/%s?download=true' % attachment.id,
            'target': 'self',
        }
