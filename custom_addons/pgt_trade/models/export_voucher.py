from odoo import _, api, fields, models
from odoo.exceptions import UserError

# 报关台账 → 会计凭证的自动转换。
#
# 口径（2026-12-03 定）：审核通过一张报关单，生成两张凭证（收入 / 成本）；
# 退税台账登记到账时生成第三张（应收出口退税 / 出口退税收益）。
# 金额一律取本位币（declaration_amount_company / cost_amount_company），
# 不做外币分录——外币重估交给 Odoo 的期末汇兑，这里再算一次会双重折算。
#
# 记账科目不允许写死在代码里：境内与香港两套科目表不同，香港主体也没有出口退税，
# 所以六个科目挂在 res.company 上，由 deploy/setup_export_accounts.py 按公司填。

VOUCHER_FIELDS = (
    ('export_revenue_account_id', '出口销售收入科目'),
    ('export_cost_account_id', '出口销售成本科目'),
    ('export_receivable_account_id', '应收外汇科目'),
    ('export_payable_account_id', '应付购货科目'),
)
REFUND_FIELDS = (
    ('export_refund_receivable_account_id', '应收出口退税科目'),
    ('export_refund_income_account_id', '出口退税收益科目'),
)


class ResCompany(models.Model):
    _inherit = 'res.company'

    export_journal_id = fields.Many2one(
        'account.journal', '出口业务日记账', check_company=True,
        help='留空则自动取该公司的「杂项操作」日记账')

    export_revenue_account_id = fields.Many2one(
        'account.account', '出口销售收入科目', check_company=True,
        domain="[('account_type', 'in', ('income', 'income_other'))]")
    export_cost_account_id = fields.Many2one(
        'account.account', '出口销售成本科目', check_company=True,
        domain="[('account_type', 'in', ('expense', 'expense_direct_cost'))]")
    export_receivable_account_id = fields.Many2one(
        'account.account', '应收外汇科目', check_company=True,
        domain="[('account_type', 'in', ('asset_receivable', 'asset_current'))]")
    export_payable_account_id = fields.Many2one(
        'account.account', '应付购货科目', check_company=True,
        domain="[('account_type', 'in', ('liability_payable', 'liability_current'))]")

    export_refund_receivable_account_id = fields.Many2one(
        'account.account', '应收出口退税科目', check_company=True,
        domain="[('account_type', 'in', ('asset_current', 'asset_receivable'))]",
        help='只有能享受出口退税的主体（境内）才需要填；香港离岸主体留空')
    export_refund_income_account_id = fields.Many2one(
        'account.account', '出口退税收益科目', check_company=True,
        domain="[('account_type', 'in', ('income', 'income_other'))]")

    def _pgt_require_accounts(self, refund=False):
        """缺科目时一次性列出全部缺项，不要让人一个个试。"""
        self.ensure_one()
        pairs = VOUCHER_FIELDS + (REFUND_FIELDS if refund else ())
        missing = [label for fname, label in pairs if not self[fname]]
        if missing:
            raise UserError(_(
                '公司「%s」还没配置出口记账科目：%s。\n'
                '请在「设置 → 公司 → 出口记账科目」补齐，或跑 deploy/setup_export_accounts.py。'
            ) % (self.name, '、'.join(missing)))
        return True

    def _pgt_export_journal(self):
        self.ensure_one()
        # sudo：审核人可能没有会计组，取日记账这一步不该拦他——
        # 拦的是「能不能审核」（role.guard），记账是审核的系统后果。
        return self.export_journal_id or self.sudo().env['account.journal'].search([
            ('company_id', '=', self.id),
            ('type', '=', 'general'),
        ], order='id', limit=1)

    def _pgt_seed_export_accounts(self, create_missing=True):
        """按科目表能力填默认记账科目。

        先找现成的（境内 5001/5401/1122/2202），找不到再按类型兜底；
        退税两个科目多数账套没有，create_missing=True 时建出来。
        香港离岸主体没有增值税退税，这两个字段保持空——空就是「不做」，
        由 _create_refund_voucher 判空跳过，不在这里造假科目。
        """
        self.ensure_one()
        Account = self.env['account.account'].with_company(self)
        accounts = Account.search([('company_ids', 'in', self.id)])

        def pick(code=None, types=(), contains=None):
            if code:
                hit = accounts.filtered(lambda a: a.code == code)
                if hit:
                    return hit[:1]
            pool = accounts.filtered(lambda a: a.account_type in types) if types else accounts
            if contains:
                pool = pool.filtered(lambda a: contains in (a.name or ''))
            return pool[:1]

        mapping = {
            'export_revenue_account_id': pick('5001', ('income',), '主营') or pick('', ('income',)),
            'export_cost_account_id': pick('5401', ('expense_direct_cost', 'expense'), '主营')
                                      or pick('', ('expense_direct_cost', 'expense'), '营业成本')
                                      or pick('', ('expense_direct_cost', 'expense')),
            'export_receivable_account_id': pick('1122', ('asset_receivable',), '应收'),
            'export_payable_account_id': pick('2202', ('liability_payable',), '应付'),
        }
        for fname, acc in mapping.items():
            if acc and not self[fname]:
                self[fname] = acc.id

        if create_missing and not self.export_refund_receivable_account_id:
            self.export_refund_receivable_account_id = Account.create({
                'name': '应收出口退税', 'code': '1221.03', 'account_type': 'asset_current',
                'company_ids': [(6, 0, [self.id])],
            })
        if create_missing and not self.export_refund_income_account_id:
            self.export_refund_income_account_id = Account.create({
                'name': '出口退税收益', 'code': '5301.90', 'account_type': 'income_other',
                'company_ids': [(6, 0, [self.id])],
            })
        return self


class PgtExportDeclaration(models.Model):
    _inherit = 'pgt.export.declaration'

    revenue_move_id = fields.Many2one('account.move', '收入凭证', readonly=True, copy=False,
                                      ondelete='restrict')
    cost_move_id = fields.Many2one('account.move', '成本凭证', readonly=True, copy=False,
                                   ondelete='restrict')
    voucher_state = fields.Selection([
        ('none', '未建账'),
        ('posted', '已入账'),
    ], '记账状态', compute='_compute_voucher_state', store=True)

    @api.depends('revenue_move_id', 'cost_move_id')
    def _compute_voucher_state(self):
        for rec in self:
            rec.voucher_state = 'posted' if (rec.revenue_move_id and rec.cost_move_id) else 'none'

    def _create_voucher(self, account_debit, account_credit, amount, partner, label, date):
        company = self.company_id
        journal = company._pgt_export_journal()
        if not journal:
            raise UserError(_('公司「%s」没有可用的杂项日记账，无法生成凭证。') % company.name)
        self.ensure_one()
        # sudo：凭证是「审核」这个业务动作的系统后果，审核人不必同时具备会计建账权。
        # 操作人记在报关单的 approved_by 上，凭证的 create_uid 是系统，两者可追溯。
        move = self.env['account.move'].sudo().create({
            'move_type': 'entry',
            'journal_id': journal.id,
            'date': date,
            'ref': '%s %s' % (self.name, label),
            'line_ids': [
                (0, 0, {
                    'account_id': account_debit.id,
                    'partner_id': partner.id if partner else False,
                    'name': '%s %s' % (self.name, label),
                    'debit': amount, 'credit': 0.0,
                }),
                (0, 0, {
                    'account_id': account_credit.id,
                    'partner_id': partner.id if partner else False,
                    'name': '%s %s' % (self.name, label),
                    'debit': 0.0, 'credit': amount,
                }),
            ],
        })
        move.action_post()
        return move

    def _create_trade_vouchers(self):
        """审核通过时调用：收入 + 成本两张凭证，幂等。

        幂等口径：已有凭证就沿用，草稿则补过账；绝不重复建。
        重算金额（例如后来补了收汇）不会改动已入账凭证——那是会计差错的范畴，
        走红冲，不在审核动作里静默改历史。
        """
        self.ensure_one()
        company = self.company_id
        company._pgt_require_accounts()
        revenue = self.declaration_amount_company
        cost = self.cost_amount_company
        if revenue <= 0 or cost <= 0:
            raise UserError(_(
                '报关单 %s 的出口额（%.2f）或成本（%.2f）为 0，不能建账。'
                '先补齐报关明细与进项发票。') % (self.name, revenue, cost))

        date = self.date or fields.Date.context_today(self)
        moves = self.env['account.move']
        if not self.revenue_move_id:
            self.revenue_move_id = self._create_voucher(
                company.export_receivable_account_id, company.export_revenue_account_id,
                revenue, self.partner_id, '出口收入', date)
            moves |= self.revenue_move_id
        if not self.cost_move_id:
            self.cost_move_id = self._create_voucher(
                company.export_cost_account_id, company.export_payable_account_id,
                cost, False, '出口成本', date)
            moves |= self.cost_move_id
        return moves

    def action_view_vouchers(self):
        self.ensure_one()
        moves = (self.revenue_move_id | self.cost_move_id)
        return {
            'type': 'ir.actions.act_window',
            'name': '报关单凭证',
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [('id', 'in', moves.ids)],
        }

    def _pgt_check_no_posted_vouchers(self):
        """已入账的报关单不能退回待提交：否则审批状态与总账会脱节。"""
        booked = self.filtered(lambda r: (r.revenue_move_id | r.cost_move_id).filtered(
            lambda m: m.state == 'posted'))
        if booked:
            raise UserError(_(
                '报关单 %s 已生成并过账凭证，不能直接退回待提交。'
                '请先在会计里红冲对应凭证。') % '、'.join(booked.mapped('name')))
        return True

    def action_reset_approval(self):
        self._pgt_check_no_posted_vouchers()
        return super().action_reset_approval()

    def unlink(self):
        booked = self.filtered(lambda r: r.revenue_move_id or r.cost_move_id)
        if booked:
            raise UserError(_('报关单 %s 已入账，不能删除；请先红冲凭证。')
                            % '、'.join(booked.mapped('name')))
        return super().unlink()


class PgtTaxRefund(models.Model):
    _inherit = 'pgt.tax.refund'

    refund_move_id = fields.Many2one('account.move', '退税凭证', readonly=True, copy=False,
                                     ondelete='restrict')

    def _create_refund_voucher(self):
        """退税款到账时确认收益：借 应收出口退税 / 贷 出口退税收益。

        只有「A · 自营退税」且主体配了退税科目才建；香港离岸主体没有增值税退税，
        科目留空就是明确表示不做，不应当在这里硬造一套。
        """
        self.ensure_one()
        if self.refund_move_id:
            return self.refund_move_id
        company = self.company_id
        if not (company.export_refund_receivable_account_id and company.export_refund_income_account_id):
            return self.env['account.move']
        if self.refund_amount <= 0:
            return self.env['account.move']
        journal = company._pgt_export_journal()
        if not journal:
            return self.env['account.move']
        move = self.env['account.move'].sudo().create({
            'move_type': 'entry',
            'journal_id': journal.id,
            'date': self.date or fields.Date.context_today(self),
            'ref': '%s 出口退税' % self.declaration_id.name,
            'line_ids': [
                (0, 0, {
                    'account_id': company.export_refund_receivable_account_id.id,
                    'name': '%s 应收出口退税' % self.declaration_id.name,
                    'debit': self.refund_amount, 'credit': 0.0,
                }),
                (0, 0, {
                    'account_id': company.export_refund_income_account_id.id,
                    'name': '%s 出口退税收益' % self.declaration_id.name,
                    'debit': 0.0, 'credit': self.refund_amount,
                }),
            ],
        })
        move.action_post()
        self.refund_move_id = move.id
        return move

    def action_mark_received(self):
        res = super().action_mark_received()
        for rec in self:
            rec._create_refund_voucher()
        return res
