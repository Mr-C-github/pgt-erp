from odoo import api, fields, models
from odoo.exceptions import UserError


class PgtIqcOrder(models.Model):
    """来料质检单（IQC）。

    社区版没有 quality 模块，这里自建最轻的一版：单据 + 明细 + 判定。
    芯片行业的特殊点：要核验原厂标签与批次一致性（防翻新/假货），
    所以明细里单独留了「标签核验」和「DateCode 一致」两个勾选项。
    """

    _name = 'pgt.iqc.order'
    _description = '来料质检单'
    _order = 'date desc, id desc'

    name = fields.Char('质检单号', default='/', copy=False, required=True)
    picking_id = fields.Many2one('stock.picking', '收货单', ondelete='set null')
    partner_id = fields.Many2one('res.partner', '供应商', required=True)
    date = fields.Date('送检日期', default=fields.Date.context_today, required=True)
    inspector_id = fields.Many2one('res.users', '检验员', default=lambda self: self.env.user)
    company_id = fields.Many2one('res.company', '公司', default=lambda self: self.env.company, required=True)

    state = fields.Selection([
        ('draft', '待检'),
        ('inspecting', '检验中'),
        ('passed', '合格'),
        ('failed', '不合格'),
        ('returned', '已退货'),
    ], '状态', default='draft', required=True)

    line_ids = fields.One2many('pgt.iqc.line', 'order_id', '检验明细')
    item_ids = fields.One2many('pgt.iqc.item', 'order_id', '检验项目')
    pass_rate = fields.Float('合格率 %', compute='_compute_pass_rate')
    note = fields.Text('备注')

    def action_export_coa_pdf(self):
        """COA 的 PDF 版：客户要的是可直接转发的文件，CSV 只适合内部核对。"""
        from odoo.addons.pgt_trade.report.pdf import pdf_attachment_action, render_coa_pdf

        self.ensure_one()
        if self.state != 'passed':
            raise UserError('只有判定合格的质检单才能出 COA。')
        return pdf_attachment_action(
            self.env, 'COA-%s.pdf' % self.name, render_coa_pdf(self))

    def action_export_coa(self):
        """导出 COA（出货检验报告）CSV，随货发客户。"""
        import base64
        import csv
        import io

        self.ensure_one()
        if self.state != 'passed':
            raise UserError('只有判定合格的质检单才能出 COA。')
        buf = io.StringIO()
        buf.write('\ufeff')
        writer = csv.writer(buf)
        writer.writerow(['质检单号', self.name])
        writer.writerow(['供应商', self.partner_id.display_name])
        writer.writerow(['送检日期', self.date])
        writer.writerow([])
        writer.writerow(['物料', 'DateCode', '送检数量', '抽检数量', '不良数量', '标签核验', 'DateCode 一致', '判定'])
        for line in self.line_ids:
            writer.writerow([
                line.product_id.display_name, line.date_code or '', line.qty, line.checked_qty,
                line.defect_qty, '通过' if line.label_verified else '未通过',
                '一致' if line.date_code_consistent else '不一致', line.result,
            ])
        if self.item_ids:
            writer.writerow([])
            writer.writerow(['检验项目', '规格要求', '实测值', '判定'])
            for item in self.item_ids:
                writer.writerow([item.name, item.spec or '', item.actual or '', item.result])
        attachment = self.env['ir.attachment'].create({
            'name': 'COA-%s.csv' % self.name,
            'datas': base64.b64encode(buf.getvalue().encode('utf-8')),
            'mimetype': 'text/csv',
        })
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/%s?download=true' % attachment.id,
            'target': 'self',
        }

    @api.depends('line_ids.result', 'line_ids.checked_qty', 'line_ids.defect_qty')
    def _compute_pass_rate(self):
        for rec in self:
            checked = sum(rec.line_ids.mapped('checked_qty'))
            defect = sum(rec.line_ids.mapped('defect_qty'))
            rec.pass_rate = ((checked - defect) / checked * 100.0) if checked else 0.0

    def action_start(self):
        self.write({'state': 'inspecting'})

    def action_pass(self):
        for rec in self:
            if not rec.line_ids:
                raise UserError('没有检验明细，不能判定合格。')
            if any(l.result != 'pass' for l in rec.line_ids):
                raise UserError('存在未通过或未判定的明细，不能整单判合格。')
        self.write({'state': 'passed'})

    def action_fail(self):
        self.write({'state': 'failed'})

    def action_return(self):
        self.write({'state': 'returned'})

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('pgt.iqc.order') or '/'
        return super().create(vals_list)


class PgtIqcLine(models.Model):
    _name = 'pgt.iqc.line'
    _description = '质检明细'

    order_id = fields.Many2one('pgt.iqc.order', '质检单', required=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', '物料', required=True)
    date_code = fields.Char('来料 DateCode')
    qty = fields.Float('送检数量', default=1.0)
    checked_qty = fields.Float('抽检数量', default=0.0)
    defect_qty = fields.Float('不良数量', default=0.0)

    # 芯片行业专用核验项
    label_verified = fields.Boolean('原厂标签核验通过')
    date_code_consistent = fields.Boolean('DateCode 与标签一致')
    appearance_ok = fields.Boolean('外观完好', default=True)

    result = fields.Selection([
        ('pending', '未判定'),
        ('pass', '合格'),
        ('fail', '不合格'),
    ], '判定', default='pending', required=True)
    disposition = fields.Selection([
        ('return', '退货'),
        ('replace', '换货'),
        ('accept', '让步接收'),
        ('scrap', '报废'),
    ], '不良处置', help='仅判为不合格时需要填写处置方式')
    note = fields.Char('说明')

    @api.onchange('checked_qty', 'defect_qty')
    def _onchange_defect(self):
        if self.checked_qty and self.defect_qty > self.checked_qty:
            self.defect_qty = self.checked_qty


class PgtIqcItem(models.Model):
    """检验项目：AQL 抽检的具体检测项（可焊性、引脚共面度、电性能等）。"""

    _name = 'pgt.iqc.item'
    _description = '质检项目'

    order_id = fields.Many2one('pgt.iqc.order', '质检单', required=True, ondelete='cascade')
    name = fields.Char('检验项目', required=True)
    spec = fields.Char('规格要求')
    actual = fields.Char('实测值')
    result = fields.Selection([
        ('pass', '合格'),
        ('fail', '不合格'),
    ], '判定', default='pass', required=True)
    note = fields.Char('说明')
