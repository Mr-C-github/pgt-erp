import uuid

from odoo import _, models
from odoo.exceptions import UserError


class PgtExportDeclarationPortal(models.Model):
    _name = 'pgt.export.declaration'
    _inherit = ['pgt.export.declaration', 'portal.mixin']

    def action_portal_regenerate_access_token(self):
        """作废旧分享链接并生成新 token（泄露后由内部员工执行）。"""
        for rec in self:
            if rec.env.user._is_public():
                raise UserError(_('请登录内部账号后操作。'))
            rec.sudo().write({'access_token': str(uuid.uuid4())})

    def _compute_access_url(self):
        for rec in self:
            rec.access_url = '/my/declarations/%s' % rec.id

    def _portal_declaration_values(self):
        """门户列表用的一行数据。只暴露客户该看的字段，成本与毛利留在内部。"""
        self.ensure_one()
        return {
            'id': self.id,
            'name': self.name,
            'date': self.date,
            'route': dict(self._fields['route'].selection).get(self.route, self.route),
            'currency': self.currency_id.name,
            'amount': self.declaration_amount,
            'match_state': dict(self._fields['match_state'].selection).get(
                self.match_state, self.match_state),
            'url': '/my/declarations/%s' % self.id,
        }


class PgtCnInvoicePortal(models.Model):
    _name = 'pgt.cn.invoice'
    _inherit = ['pgt.cn.invoice', 'portal.mixin']

    def _compute_access_url(self):
        for rec in self:
            rec.access_url = '/my/tax-invoices/%s' % rec.id
