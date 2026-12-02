import base64
import csv
import io

from odoo import _, api, fields, models
from odoo.exceptions import UserError

# 期初数据是所有上线项目的第一道坎：客户/供应商/产品/期初库存/未结应收应付
# 都在 Excel 里，逐条手录不现实。这里用同一个向导按类型分发，避免五套界面。
_COLUMNS = {
    'partner': {
        'name': ('name', '名称', '客户名称', '往来单位'),
        'kind': ('kind', '类型', '角色'),
        'vat': ('vat', '税号', '统一社会信用代码'),
        'phone': ('phone', '电话'),
        'email': ('email', '邮箱'),
        'street': ('street', '地址'),
    },
    'product': {
        'name': ('name', '名称', '产品名称'),
        'code': ('code', '编码', '默认编码', '物料编码'),
        'price': ('price', '售价', '销售价'),
        'cost': ('cost', '成本', '成本价'),
        'type': ('type', '类型'),
        'hs_code': ('hs_code', 'HS编码', '商品编码'),
    },
    'stock': {
        'code': ('code', '编码', '物料编码'),
        'qty': ('qty', '数量', '期初数量'),
        'cost': ('cost', '成本', '成本单价'),
        'location': ('location', '库位'),
    },
    'ar_ap': {
        'partner': ('partner', '往来单位', '客户', '供应商'),
        'direction': ('direction', '方向', '应收应付'),
        'amount': ('amount', '金额', '未结金额'),
        'date': ('date', '到期日', '日期'),
        'label': ('label', '摘要', '说明'),
    },
}

_DIRECTION_ALIASES = {
    '应收': 'receivable', 'ar': 'receivable', 'receivable': 'receivable',
    '应付': 'payable', 'ap': 'payable', 'payable': 'payable',
}
_PARTNER_KIND = {
    '客户': (1, 0), 'customer': (1, 0),
    '供应商': (0, 1), 'supplier': (0, 1),
    '两者': (1, 1), 'both': (1, 1),
}
_PRODUCT_TYPE = {'商品': 'consu', 'goods': 'consu', 'consu': 'consu',
                 '服务': 'service', 'service': 'service'}


class PgtOpeningImport(models.TransientModel):
    _name = 'pgt.opening.import'
    _description = '期初数据导入'

    data_type = fields.Selection([
        ('partner', '往来单位（客户 / 供应商）'),
        ('product', '产品'),
        ('stock', '期初库存'),
        ('ar_ap', '未结应收应付'),
    ], '导入类型', required=True, default='partner')
    attachment = fields.Binary('CSV 文件', required=True)
    filename = fields.Char('文件名')
    location_id = fields.Many2one('stock.location', '默认库位',
                                  domain=[('usage', '=', 'internal')])
    journal_id = fields.Many2one('account.journal', '期初凭证日记账',
                                 domain=[('type', '=', 'general')])
    receivable_account_id = fields.Many2one('account.account', '应收科目',
                                            domain=[('account_type', '=', 'asset_receivable')])
    payable_account_id = fields.Many2one('account.account', '应付科目',
                                         domain=[('account_type', '=', 'liability_payable')])
    counterpart_account_id = fields.Many2one('account.account', '对方科目',
                                             help='期初余额的对方科目，通常是「期初余额」权益科目')

    # ---- 解析 ----
    def _rows(self):
        self.ensure_one()
        try:
            raw = base64.b64decode(self.attachment).decode('utf-8-sig')
        except UnicodeDecodeError:
            raise UserError(_('文件不是 UTF-8 编码，请另存为 UTF-8 CSV 后再导入。'))
        reader = csv.DictReader(io.StringIO(raw))
        if not reader.fieldnames:
            raise UserError(_('CSV 为空或没有表头。'))
        return list(reader), reader.fieldnames

    def _col(self, row, key):
        for alias in _COLUMNS[self.data_type][key]:
            if alias in row and row[alias] not in (None, ''):
                return row[alias].strip()
        return ''

    def _require(self, headers, keys):
        missing = [k for k in keys if not any(a in headers for a in _COLUMNS[self.data_type][k])]
        if missing:
            raise UserError(_('CSV 缺少必需列：%s') % '、'.join(
                _COLUMNS[self.data_type][k][0] for k in missing))

    # ---- 分发 ----
    def action_import(self):
        self.ensure_one()
        rows, headers = self._rows()
        handler = getattr(self, '_import_%s' % self.data_type)
        created, skipped, failed = handler(rows, headers)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('导入完成'),
                'message': _('新增 %(c)s 条，跳过 %(s)s 条，失败 %(f)s 条。',
                             c=created, s=skipped, f=failed),
                'type': 'warning' if failed else 'success',
                'next': {'type': 'act_window_close'},
            },
        }

    # ---- 往来单位 ----
    def _import_partner(self, rows, headers):
        self._require(headers, ('name',))
        Partner = self.env['res.partner']
        created = skipped = failed = 0
        for row in rows:
            name = self._col(row, 'name')
            if not name:
                failed += 1
                continue
            if Partner.search_count([('name', '=', name)]):
                skipped += 1
                continue
            is_customer, is_supplier = _PARTNER_KIND.get(
                self._col(row, 'kind').lower(), (1, 0))
            Partner.create({
                'name': name,
                'customer_rank': is_customer,
                'supplier_rank': is_supplier,
                'vat': self._col(row, 'vat') or False,
                'phone': self._col(row, 'phone') or False,
                'email': self._col(row, 'email') or False,
                'street': self._col(row, 'street') or False,
            })
            created += 1
        return created, skipped, failed

    # ---- 产品 ----
    def _import_product(self, rows, headers):
        self._require(headers, ('name',))
        Product = self.env['product.template']
        created = skipped = failed = 0
        for row in rows:
            name = self._col(row, 'name')
            code = self._col(row, 'code')
            if not name:
                failed += 1
                continue
            domain = [('default_code', '=', code)] if code else [('name', '=', name)]
            if Product.search_count(domain):
                skipped += 1
                continue
            ptype = _PRODUCT_TYPE.get(self._col(row, 'type').lower(), 'consu')
            try:
                price = float(self._col(row, 'price') or 0.0)
                cost = float(self._col(row, 'cost') or 0.0)
            except ValueError:
                failed += 1
                continue
            vals = {
                'name': name,
                'default_code': code or False,
                'list_price': price,
                'standard_price': cost,
                'type': ptype,
                'is_storable': ptype == 'consu',
                'purchase_ok': True,
                'sale_ok': True,
            }
            hs = self._col(row, 'hs_code')
            if hs and 'hs_code' in Product._fields:
                vals['hs_code'] = hs
            Product.create(vals)
            created += 1
        return created, skipped, failed

    # ---- 期初库存 ----
    def _import_stock(self, rows, headers):
        self._require(headers, ('code', 'qty'))
        Quant = self.env['stock.quant']
        Product = self.env['product.product']
        default_location = self.location_id or self.env['stock.location'].search(
            [('usage', '=', 'internal')], limit=1)
        if not default_location:
            raise UserError(_('没有内部库位，无法导入期初库存。'))
        created = skipped = failed = 0
        for row in rows:
            code = self._col(row, 'code')
            product = Product.search([('default_code', '=', code)], limit=1)
            try:
                qty = float(self._col(row, 'qty'))
            except ValueError:
                failed += 1
                continue
            if not product:
                failed += 1
                continue
            location = default_location
            loc_name = self._col(row, 'location')
            if loc_name:
                location = self.env['stock.location'].search(
                    [('name', '=', loc_name), ('usage', '=', 'internal')], limit=1) or location
            quant = Quant.search([
                ('product_id', '=', product.id), ('location_id', '=', location.id)], limit=1)
            if quant and quant.quantity:
                skipped += 1
                continue
            if not quant:
                quant = Quant.create({'product_id': product.id, 'location_id': location.id})
            quant.inventory_quantity = qty
            quant.action_apply_inventory()
            created += 1
        return created, skipped, failed

    # ---- 未结应收应付 ----
    def _import_ar_ap(self, rows, headers):
        self._require(headers, ('partner', 'direction', 'amount'))
        if not (self.receivable_account_id and self.payable_account_id and self.journal_id
                and self.counterpart_account_id):
            raise UserError(_('导入未结应收应付需要先填：应收科目、应付科目、对方科目、期初凭证日记账。'))
        Partner = self.env['res.partner']
        Move = self.env['account.move']
        created = skipped = failed = 0
        for row in rows:
            name = self._col(row, 'partner')
            direction = _DIRECTION_ALIASES.get(self._col(row, 'direction').lower())
            try:
                amount = float(self._col(row, 'amount').replace(',', ''))
            except ValueError:
                failed += 1
                continue
            partner = Partner.search([('name', '=', name)], limit=1) if name else None
            if not partner or not direction or amount <= 0:
                failed += 1
                continue
            label = self._col(row, 'label') or _('期初未结 %s') % name
            # 已存在同伙伴同金额的期初分录则跳过，避免重复导入
            if Move.search_count([
                ('ref', '=', label), ('partner_id', '=', partner.id),
                ('move_type', '=', 'entry'), ('state', '!=', 'cancel'),
            ]):
                skipped += 1
                continue
            account = (self.receivable_account_id if direction == 'receivable'
                       else self.payable_account_id)
            debit = amount if direction == 'receivable' else 0.0
            credit = 0.0 if direction == 'receivable' else amount
            move = Move.create({
                'move_type': 'entry',
                'date': self._row_date(row) or fields.Date.context_today(self),
                'journal_id': self.journal_id.id,
                'ref': label,
                # 凭证头的 partner_id 在 Odoo 19 不再是行上算出来的，必须显式写
                'partner_id': partner.id,
                'line_ids': [
                    (0, 0, {
                        'name': label, 'partner_id': partner.id, 'account_id': account.id,
                        'debit': debit, 'credit': credit,
                    }),
                    (0, 0, {
                        'name': label, 'account_id': self.counterpart_account_id.id,
                        'debit': credit, 'credit': debit,
                    }),
                ],
            })
            move.action_post()
            created += 1
        return created, skipped, failed

    def _row_date(self, row):
        raw = self._col(row, 'date')
        if not raw:
            return False
        try:
            return fields.Date.to_date(raw)
        except (ValueError, TypeError):
            return False
