from odoo import _, fields, models
from odoo.exceptions import UserError


class PgtExportDeclaration(models.Model):
    """报关单审批：经办提交 → 财务复核，复核通过才能出退税台账 / 综服结算单。"""

    _inherit = 'pgt.export.declaration'

    approval_state = fields.Selection([
        ('draft', '待提交'),
        ('submitted', '待复核'),
        ('approved', '已复核'),
        ('rejected', '已退回'),
    ], '审批状态', default='draft', copy=False, index=True)
    submitted_by = fields.Many2one('res.users', '提交人', readonly=True, copy=False)
    submitted_date = fields.Datetime('提交时间', readonly=True, copy=False)
    approved_by = fields.Many2one('res.users', '复核人', readonly=True, copy=False)
    approved_date = fields.Datetime('复核时间', readonly=True, copy=False)
    approval_note = fields.Text('审批意见', copy=False)

    def _check_approver(self):
        """复核动作在 Python 层也要校验群组。

        只靠视图 groups= 是假守卫：RPC 调用可绕过界面直接调方法。
        口径统一由 pgt.role.guard 提供（含系统管理员应急通道），
        不在这里再写一份，避免两处判断分叉。
        """
        self._pgt_require('approver', _('复核报关单'))

    def action_submit(self):
        for rec in self:
            if rec.approval_state == 'approved':
                raise UserError(_('报关单 %s 已复核，无需重复提交。') % rec.name)
            if rec.match_state == 'missing':
                raise UserError(_('报关单 %s 单据不全，补齐进项发票与收汇记录后再提交。') % rec.name)
            rec.write({
                'approval_state': 'submitted',
                'submitted_by': self.env.user.id,
                'submitted_date': fields.Datetime.now(),
            })

    def action_approve(self):
        self._check_approver()
        for rec in self:
            if rec.approval_state != 'submitted':
                raise UserError(_('只有「待复核」的报关单可以复核，当前为「%s」。')
                                % dict(rec._fields['approval_state'].selection)[rec.approval_state])
            rec.write({
                'approval_state': 'approved',
                'approved_by': self.env.user.id,
                'approved_date': fields.Datetime.now(),
            })
            # 审核即入账：收入 / 成本两张凭证由系统生成（见 pgt_trade/models/export_voucher.py）。
            # 缺科目就直接抛错，不允许出现「已复核但账上没钱」的中间态。
            rec._create_trade_vouchers()

    def action_reject(self):
        self._check_approver()
        for rec in self:
            if rec.approval_state != 'submitted':
                raise UserError(_('只有「待复核」的报关单可以退回。'))
            rec.write({'approval_state': 'rejected', 'approved_by': self.env.user.id})

    def action_reset_approval(self):
        self._check_approver()
        # 已入账就不能退回：审批状态与总账必须同步（守卫在 pgt_trade/export_voucher.py）
        self._pgt_check_no_posted_vouchers()
        self.write({
            'approval_state': 'draft',
            'submitted_by': False, 'submitted_date': False,
            'approved_by': False, 'approved_date': False,
        })

    def _check_approval(self, action_label):
        for rec in self:
            if rec.approval_state != 'approved':
                raise UserError(_('报关单 %s 尚未通过财务复核，不能%s。') % (rec.name, action_label))

    def action_create_refund(self):
        for rec in self:
            if rec.route == 'a_self':
                rec._check_approval(_('生成退税台账'))
        return super().action_create_refund()

    def action_create_statement(self):
        for rec in self:
            if rec.route == 'b_agent':
                rec._check_approval(_('生成综服结算单'))
        return super().action_create_statement()
