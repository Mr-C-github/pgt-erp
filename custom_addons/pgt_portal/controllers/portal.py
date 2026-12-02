from odoo import http
from odoo.http import request

from odoo.addons.portal.controllers.portal import CustomerPortal, pager as portal_pager

from odoo.addons.pgt_trade.report.pdf import render_declaration_pdf


class PgtDeclarationPortal(CustomerPortal):
    """客户门户：报关单列表 / 详情 / PDF 下载。

    access_token 是唯一的免登录入口；不带 token 时必须已登录且伙伴匹配，
    否则伪造 id 就能读到别家的单证。
    """

    def _declaration_domain(self, partner):
        return [('partner_id', 'child_of', partner.commercial_partner_id.id)]

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        partner = request.env.user.partner_id
        if 'declaration_count' in counters:
            values['declaration_count'] = request.env['pgt.export.declaration'].search_count(
                self._declaration_domain(partner))
        if 'tax_invoice_count' in counters:
            values['tax_invoice_count'] = request.env['pgt.cn.invoice'].search_count(
                [('partner_id', 'child_of', partner.commercial_partner_id.id),
                 ('state', '=', 'issued')])
        return values

    @http.route(['/my/declarations', '/my/declarations/page/<int:page>'],
                type='http', auth='user', website=True)
    def portal_my_declarations(self, page=1, sortby=None, search=None, **kw):
        partner = request.env.user.partner_id
        Declaration = request.env['pgt.export.declaration']
        domain = self._declaration_domain(partner)

        if search:
            domain = domain + [('name', 'ilike', search)]
        total = Declaration.search_count(domain)
        pager = portal_pager(
            url='/my/declarations', url_args={'search': search}, total=total,
            page=page, step=20,
        )
        declarations = Declaration.search(
            domain, limit=20, offset=pager['offset'], order='date desc, id desc')
        values = self._prepare_portal_layout_values() if hasattr(
            self, '_prepare_portal_layout_values') else {}
        values.update({
            'page_name': 'declaration',
            'declarations': declarations,
            'pager': pager,
            'default_url': '/my/declarations',
            'searchbar_inputs': {
                'name': {'input': 'name', 'label': '报关单号'},
            },
            'search': search,
        })
        return request.render('pgt_portal.portal_my_declarations', values)

    @http.route(['/my/declarations/<int:declaration_id>'],
                type='http', auth='public', website=True)
    def portal_declaration_detail(self, declaration_id, access_token=None, **kw):
        declaration = self._declaration_from_token(declaration_id, access_token)
        if not declaration:
            return request.redirect('/my')
        values = {
            'page_name': 'declaration',
            'declaration': declaration,
            'lines': declaration.sudo().line_ids,
            'invoices': declaration.sudo().input_invoice_ids,
            'receipts': declaration.sudo().fx_receipt_ids,
            'can_download': True,
        }
        return request.render('pgt_portal.portal_declaration_detail', values)

    @http.route(['/my/declarations/<int:declaration_id>/pdf'],
                type='http', auth='public', website=True)
    def portal_declaration_pdf(self, declaration_id, access_token=None, **kw):
        declaration = self._declaration_from_token(declaration_id, access_token)
        if not declaration:
            return request.redirect('/my')
        pdf = render_declaration_pdf(declaration.sudo())
        filename = 'declaration-%s.pdf' % declaration.name.replace('/', '-')
        return request.make_response(
            pdf,
            headers=[
                ('Content-Type', 'application/pdf'),
                ('Content-Disposition', 'attachment; filename="%s"' % filename),
                ('Content-Length', len(pdf)),
            ],
        )

    @http.route(['/my/tax-invoices'], type='http', auth='user', website=True)
    def portal_my_tax_invoices(self, **kw):
        partner = request.env.user.partner_id
        invoices = request.env['pgt.cn.invoice'].search([
            ('partner_id', 'child_of', partner.commercial_partner_id.id),
            ('state', '=', 'issued'),
        ], order='issue_date desc, id desc')
        return request.render('pgt_portal.portal_my_tax_invoices', {
            'page_name': 'tax_invoice',
            'invoices': invoices,
            'default_url': '/my/tax-invoices',
        })

    def _declaration_from_token(self, declaration_id, access_token):
        """token 优先；没有 token 时退回「已登录 + 伙伴匹配」，两条都不满足就返回空。"""
        Declaration = request.env['pgt.export.declaration'].sudo()
        declaration = Declaration.browse(declaration_id).exists()
        if not declaration:
            return None
        if access_token:
            if not declaration.access_token or declaration.access_token != access_token:
                return None
            return declaration
        if request.env.user._is_public():
            return None
        partner = request.env.user.partner_id
        if declaration.partner_id.commercial_partner_id != partner.commercial_partner_id:
            return None
        return declaration
