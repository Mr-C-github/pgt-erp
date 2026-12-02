"""中文 PDF 输出。

环境里没有 wkhtmltopdf，Odoo 的 QWeb PDF 走不通，因此用 reportlab 直出。
中文的关键是注册一个含 CJK 字形的 TTF——不注册会全部渲染成方块。
"""

import base64
import io

from odoo import _, models
from odoo.exceptions import UserError
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

# macOS 自带 Arial Unicode 覆盖 CJK；Linux 部署换 Noto Sans CJK。
_FONT_CANDIDATES = (
    '/Library/Fonts/Arial Unicode.ttf',
    '/System/Library/Fonts/Supplemental/Arial Unicode.ttf',
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
)
_FONT_NAME = 'PgtCJK'
_registered = False


def _font():
    global _registered
    if _registered:
        return _FONT_NAME
    import os

    for path in _FONT_CANDIDATES:
        if not os.path.exists(path):
            continue
        try:
            if path.endswith('.ttc'):
                pdfmetrics.registerFont(TTFont(_FONT_NAME, path, subfontIndex=0))
            else:
                pdfmetrics.registerFont(TTFont(_FONT_NAME, path))
            _registered = True
            return _FONT_NAME
        except Exception:  # 字体文件损坏或格式不支持时继续找下一个
            continue
    raise UserError(_('没有可用的中文字体，PDF 会显示成方块。'
                      '请安装 Noto Sans CJK 或 Arial Unicode 后重试。'))


def _styles():
    font = _font()
    base = getSampleStyleSheet()
    return {
        'title': ParagraphStyle('pgt-title', parent=base['Title'], fontName=font, fontSize=16,
                                leading=22),
        'h2': ParagraphStyle('pgt-h2', parent=base['Heading2'], fontName=font, fontSize=11,
                             leading=16, spaceBefore=8),
        'body': ParagraphStyle('pgt-body', parent=base['Normal'], fontName=font, fontSize=9,
                               leading=13),
        'cell': ParagraphStyle('pgt-cell', parent=base['Normal'], fontName=font, fontSize=8.5,
                               leading=11),
    }


def _table(data, widths, styles):
    rows = [[Paragraph(str(cell), styles['cell']) for cell in row] for row in data]
    table = Table(rows, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#999999')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#EEF2F7')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    return table


def _number(value, currency=None):
    text = '{:,.2f}'.format(value or 0.0)
    return '%s %s' % (text, currency.name) if currency else text


def render_declaration_pdf(decl):
    """出口报关单：给货代 / 客户 / 存档用的一页纸。"""
    styles = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4,
                            leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=15 * mm, bottomMargin=15 * mm,
                            title='%s 出口报关单' % decl.name)
    story = [Paragraph('出口报关单', styles['title']), Spacer(1, 4 * mm)]

    head = [
        ['报关单号', decl.name or '', '申报日期', str(decl.date or '')],
        ['外商 / 客户', decl.partner_id.display_name, '退税路线', dict(decl._fields['route'].selection)[decl.route]],
        ['结算币种', decl.currency_id.name, '三单状态', dict(decl._fields['match_state'].selection)[decl.match_state]],
        ['综服代理', decl.agent_id.display_name or '—', '匹配容差', '%.2f%%' % decl.tolerance],
    ]
    story.append(_table(head, [28 * mm, 62 * mm, 26 * mm, 54 * mm], styles))
    story.append(Spacer(1, 5 * mm))

    story.append(Paragraph('报关明细', styles['h2']))
    lines = [['品名', 'HS 编码', '批次', '数量', '单价', '小计', '退税率', '应退']]
    for line in decl.line_ids:
        lines.append([
            line.product_name, line.hs_code, line.lot_ref or '—',
            '%g' % line.qty, _number(line.price_unit), _number(line.subtotal),
            '%.2f%%' % line.tax_rate, _number(line.refund_amount),
        ])
    lines.append(['合计', '', '', '', '', _number(decl.declaration_amount), '', ''])
    story.append(_table(lines, [34 * mm, 30 * mm, 22 * mm, 14 * mm, 20 * mm, 24 * mm, 18 * mm, 18 * mm],
                        styles))
    story.append(Spacer(1, 5 * mm))

    story.append(Paragraph('单据与利润', styles['h2']))
    summary = [
        ['项目', '金额（本位币）'],
        ['报关金额', _number(decl.declaration_amount_company, decl.company_currency_id)],
        ['购进成本', _number(decl.cost_amount_company, decl.company_currency_id)],
        ['退税收入', _number(decl.refund_amount_company, decl.company_currency_id)],
        ['综服服务费', _number(decl.agent_fee_company, decl.company_currency_id)],
        ['单票毛利', _number(decl.gross_profit_company, decl.company_currency_id)],
        ['毛利率', '%.2f%%' % decl.margin_percent],
        ['资金占用天数', '%s 天' % decl.capital_days],
    ]
    story.append(_table(summary, [70 * mm, 60 * mm], styles))

    if decl.input_invoice_ids:
        story.append(Spacer(1, 5 * mm))
        story.append(Paragraph('进项发票', styles['h2']))
        invoices = [['发票号', '开票日期', '供应商', '价税合计', '税额', '不含税（本位币）']]
        for inv in decl.input_invoice_ids:
            invoices.append([
                inv.number, str(inv.date or ''), inv.supplier_id.display_name or '—',
                _number(inv.amount, inv.currency_id), _number(inv.tax_amount, inv.currency_id),
                _number(inv.net_amount_company, decl.company_currency_id),
            ])
        story.append(_table(invoices, [34 * mm, 22 * mm, 40 * mm, 24 * mm, 20 * mm, 30 * mm], styles))

    if decl.fx_receipt_ids:
        story.append(Spacer(1, 5 * mm))
        story.append(Paragraph('收汇记录', styles['h2']))
        receipts = [['收汇日期', '原币金额', '汇率', '本位币金额']]
        for rec in decl.fx_receipt_ids:
            receipts.append([
                str(rec.date or ''), _number(rec.amount, rec.currency_id),
                '%.6f' % (rec.exchange_rate or 1.0),
                _number(rec.amount_company, decl.company_currency_id),
            ])
        story.append(_table(receipts, [30 * mm, 34 * mm, 28 * mm, 40 * mm], styles))

    story.append(Spacer(1, 8 * mm))
    story.append(Paragraph('本单据由系统生成，与三单匹配状态、退税台账口径一致。', styles['body']))
    doc.build(story)
    return buf.getvalue()


def render_statement_pdf(statement):
    """综服结算单：给代理对账用。"""
    styles = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=15 * mm, bottomMargin=15 * mm,
                            title='%s 综服结算单' % statement.name)
    decl = statement.declaration_id
    story = [Paragraph('综服结算单', styles['title']), Spacer(1, 4 * mm)]
    head = [
        ['结算单号', statement.name, '结算日期', str(statement.date or '')],
        ['对应报关单', decl.name, '外贸综服', statement.agent_id.display_name or '—'],
        ['外商 / 客户', decl.partner_id.display_name, '状态',
         dict(statement._fields['state'].selection)[statement.state]],
    ]
    story.append(_table(head, [28 * mm, 62 * mm, 26 * mm, 54 * mm], styles))
    story.append(Spacer(1, 5 * mm))
    rows = [
        ['项目', '金额（%s）' % statement.currency_id.name],
        ['出口额', _number(statement.export_amount)],
        ['服务费率', '%.3f%%' % statement.fee_rate],
        ['服务费', _number(statement.fee_amount)],
        ['应结金额', _number(statement.expected_net)],
        ['实结金额', _number(statement.received_amount)],
        ['差额', _number(statement.diff_amount)],
    ]
    story.append(_table(rows, [70 * mm, 60 * mm], styles))
    if statement.note:
        story.append(Spacer(1, 5 * mm))
        story.append(Paragraph(statement.note, styles['body']))
    doc.build(story)
    return buf.getvalue()


def render_coa_pdf(order):
    """COA（出货检验报告）：随货发客户。"""
    styles = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=15 * mm, bottomMargin=15 * mm,
                            title='%s COA' % order.name)
    story = [Paragraph('出货检验报告（COA）', styles['title']), Spacer(1, 4 * mm)]
    head = [
        ['质检单号', order.name, '送检日期', str(order.date or '')],
        ['供应商', order.partner_id.display_name, '检验员', order.inspector_id.name or '—'],
        ['合格率', '%.2f%%' % order.pass_rate, '结论',
         dict(order._fields['state'].selection)[order.state]],
    ]
    story.append(_table(head, [28 * mm, 62 * mm, 26 * mm, 54 * mm], styles))
    story.append(Spacer(1, 5 * mm))
    story.append(Paragraph('检验明细', styles['h2']))
    rows = [['物料', 'DateCode', '送检', '抽检', '不良', '标签核验', 'DateCode 一致', '判定']]
    for line in order.line_ids:
        rows.append([
            line.product_id.display_name, line.date_code or '—', '%g' % line.qty,
            '%g' % line.checked_qty, '%g' % line.defect_qty,
            '通过' if line.label_verified else '未通过',
            '一致' if line.date_code_consistent else '不一致',
            dict(line._fields['result'].selection)[line.result],
        ])
    story.append(_table(rows, [42 * mm, 22 * mm, 14 * mm, 14 * mm, 14 * mm, 20 * mm, 24 * mm, 18 * mm],
                        styles))
    if order.item_ids:
        story.append(Spacer(1, 5 * mm))
        story.append(Paragraph('检验项目', styles['h2']))
        items = [['项目', '规格要求', '实测值', '判定']]
        for item in order.item_ids:
            items.append([item.name, item.spec or '—', item.actual or '—',
                          dict(item._fields['result'].selection)[item.result]])
        story.append(_table(items, [50 * mm, 50 * mm, 50 * mm, 20 * mm], styles))
    doc.build(story)
    return buf.getvalue()


def pdf_attachment_action(env, name, content):
    """把 PDF 存成附件并返回下载动作。"""
    attachment = env['ir.attachment'].create({
        'name': name,
        'datas': base64.b64encode(content),
        'mimetype': 'application/pdf',
    })
    return {
        'type': 'ir.actions.act_url',
        'url': '/web/content/%s?download=true' % attachment.id,
        'target': 'self',
    }


class PgtDeclarationPdf(models.Model):
    _inherit = 'pgt.export.declaration'

    def action_print_pdf(self):
        self.ensure_one()
        return pdf_attachment_action(
            self.env, '报关单-%s.pdf' % self.name, render_declaration_pdf(self))


class PgtStatementPdf(models.Model):
    _inherit = 'pgt.agent.statement'

    def action_print_pdf(self):
        self.ensure_one()
        return pdf_attachment_action(
            self.env, '结算单-%s.pdf' % self.name, render_statement_pdf(self))
