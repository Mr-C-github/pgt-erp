from odoo import api, fields, models


class PgtDocument(models.Model):
    """单据影像档案：报关 / 发票 / 提单 / 箱单 / 合同 / 银行回单统一挂附件。

    附件存在 ir.attachment 上，通过关联表挂到本单据，写入时把 res_model / res_id
    回填，这样标准文件控件上传的文件也能在「附件」页签里按单据检索到。
    """

    _name = 'pgt.document'
    _description = '单据影像档案'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'

    company_id = fields.Many2one(
        'res.company', '公司', required=True, index=True,
        default=lambda self: self.env.company)
    name = fields.Char('单据名称', required=True, tracking=True)
    doc_type = fields.Selection([
        ('declaration', '出口报关单'),
        ('invoice', '增值税发票'),
        ('packing_list', '装箱单'),
        ('bl', '提单 / 运单'),
        ('contract', '购销合同'),
        ('bank', '银行回单'),
        ('certificate', '认证 / 资质证书'),
        ('other', '其他'),
    ], '单据类型', required=True, default='declaration', tracking=True)
    partner_id = fields.Many2one('res.partner', '往来单位')
    declaration_id = fields.Many2one('pgt.export.declaration', '关联报关单', ondelete='set null')
    reference = fields.Char('关联单号', help='报关单号 / 发票号 / 提单号，用于与外部单据对照')
    date = fields.Date('单据日期', required=True, default=fields.Date.context_today)
    expiry_date = fields.Date('有效期至', help='证书类单据填写；到期前 30 天在列表标红')
    note = fields.Text('备注')
    attachment_ids = fields.Many2many(
        'ir.attachment', 'pgt_document_attachment_rel', 'document_id', 'attachment_id', '附件')
    attachment_count = fields.Integer('附件数', compute='_compute_attachment_count', store=True)
    is_expired = fields.Boolean('已过期', compute='_compute_expiry')
    days_to_expiry = fields.Integer('剩余天数', compute='_compute_expiry')
    state = fields.Selection([
        ('draft', '待归档'),
        ('filed', '已归档'),
    ], '状态', default='draft', tracking=True)

    @api.depends('attachment_ids')
    def _compute_attachment_count(self):
        for rec in self:
            rec.attachment_count = len(rec.attachment_ids)

    @api.depends('expiry_date')
    def _compute_expiry(self):
        today = fields.Date.context_today(self)
        for rec in self:
            if not rec.expiry_date:
                rec.is_expired = False
                rec.days_to_expiry = 0
                continue
            rec.days_to_expiry = (rec.expiry_date - today).days
            rec.is_expired = rec.days_to_expiry < 0

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._bind_attachments()
        return records

    def write(self, vals):
        res = super().write(vals)
        if 'attachment_ids' in vals:
            self._bind_attachments()
        return res

    def _bind_attachments(self):
        """把附件挂到本单据上，否则标准上传控件留下的附件查不到。"""
        for rec in self:
            if rec.attachment_ids:
                rec.attachment_ids.write({'res_model': self._name, 'res_id': rec.id})

    def action_file(self):
        self.write({'state': 'filed'})

    def action_reset(self):
        self.write({'state': 'draft'})
