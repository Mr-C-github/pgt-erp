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
    pass_rate = fields.Float('合格率 %', compute='_compute_pass_rate')
    note = fields.Text('备注')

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
    note = fields.Char('说明')

    @api.onchange('checked_qty', 'defect_qty')
    def _onchange_defect(self):
        if self.checked_qty and self.defect_qty > self.checked_qty:
            self.defect_qty = self.checked_qty
