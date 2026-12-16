from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestExportVouchers(TransactionCase):
    """审核即入账：收入 / 成本两张凭证，退税到账再补第三张。

    这一层的风险不是算错金额（金额复用已算好的本位币字段），而是
    「重复建账」「已入账还能退款」「缺科目时静默不记账」。
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company._pgt_seed_export_accounts(create_missing=True)
        cls.approver = cls.env["res.users"].create({
            "name": "凭证复核员", "login": "voucher_approver",
            "group_ids": [(6, 0, [cls.env.ref("base.group_user").id,
                                  cls.env.ref("pgt_trade.group_approver").id])],
        })
        cls.customer = cls.env["res.partner"].create({"name": "凭证客户"})
        cls.env["pgt.tax.rate"].create({
            "code": "8542320090", "name": "集成电路", "rate": 13.0, "date_from": "2026-01-01",
        })

    def _matched(self, price=1000.0, amount=600.0, tax=78.0):
        decl = self.env["pgt.export.declaration"].create({
            "partner_id": self.customer.id, "route": "a_self", "tolerance": 1.0,
            "date": "2026-03-02",
            "line_ids": [(0, 0, {"product_name": "MCU", "hs_code": "8542320090",
                                 "qty": 1, "price_unit": price})],
        })
        self.env["pgt.input.invoice"].create({
            "declaration_id": decl.id, "number": "V-INV", "date": "2026-02-01",
            "amount": amount, "tax_amount": tax,
        })
        self.env["pgt.fx.receipt"].create({
            "declaration_id": decl.id, "date": "2026-03-10", "amount": price, "exchange_rate": 1.0,
        })
        self.assertEqual(decl.match_state, "matched", "夹具应构成三单匹配")
        return decl

    def test_approve_books_revenue_and_cost(self):
        decl = self._matched(price=1000.0, amount=600.0, tax=78.0)
        decl.action_submit()
        decl.with_user(self.approver).action_approve()

        self.assertTrue(decl.revenue_move_id, "审核后应有收入凭证")
        self.assertTrue(decl.cost_move_id, "审核后应有成本凭证")
        self.assertEqual(decl.voucher_state, "posted")
        for move in decl.revenue_move_id | decl.cost_move_id:
            self.assertEqual(move.state, "posted")
            self.assertAlmostEqual(
                sum(move.line_ids.mapped("debit")), sum(move.line_ids.mapped("credit")), places=2)
        self.assertAlmostEqual(decl.revenue_move_id.line_ids.filtered(
            lambda l: l.account_id == self.company.export_revenue_account_id).credit,
            decl.declaration_amount_company, places=2)
        self.assertAlmostEqual(decl.cost_move_id.line_ids.filtered(
            lambda l: l.account_id == self.company.export_cost_account_id).debit,
            decl.cost_amount_company, places=2)

    def test_voucher_generation_is_idempotent(self):
        decl = self._matched()
        decl.action_submit()
        decl.with_user(self.approver).action_approve()
        first = decl.revenue_move_id | decl.cost_move_id
        # 再跑一次生成逻辑（模拟重复调用 / 反向同步），不得新增凭证
        again = decl._create_trade_vouchers()
        self.assertEqual(len(again), 0, "已入账时不再新建")
        self.assertEqual(decl.revenue_move_id | decl.cost_move_id, first)
        self.assertEqual(self.env["account.move"].search_count([
            ("ref", "like", decl.name + "%")]), 2)

    def test_booked_declaration_cannot_be_reset_or_deleted(self):
        decl = self._matched()
        decl.action_submit()
        decl.with_user(self.approver).action_approve()
        with self.assertRaises(UserError):
            decl.with_user(self.approver).action_reset_approval()
        with self.assertRaises(UserError):
            decl.unlink()

    def test_missing_accounts_raise_instead_of_silent_skip(self):
        decl = self._matched()
        decl.action_submit()
        self.company.write({
            "export_revenue_account_id": False,
            "export_cost_account_id": False,
            "export_receivable_account_id": False,
            "export_payable_account_id": False,
        })
        with self.assertRaises(UserError) as caught:
            decl.with_user(self.approver).action_approve()
        self.assertIn("出口销售收入科目", str(caught.exception))
        self.assertEqual(decl.approval_state, "submitted", "建账失败必须整单回滚")

    def test_refund_received_books_refund_voucher_once(self):
        decl = self._matched()
        decl.action_submit()
        decl.with_user(self.approver).action_approve()
        refund = self.env["pgt.tax.refund"].create({"declaration_id": decl.id})
        self.assertTrue(refund.refund_amount > 0)
        # 确认/到账是财务动作，用管理员跑；这里验的是凭证生成，不是角色守卫
        refund.action_confirm()
        refund.action_mark_received()
        move = refund.refund_move_id
        self.assertTrue(move, "到账时应确认退税收益")
        self.assertEqual(move.state, "posted")
        self.assertAlmostEqual(move.line_ids.filtered(
            lambda l: l.account_id == self.company.export_refund_receivable_account_id).debit,
            refund.refund_amount, places=2)
        # 再调一次不得重复建
        refund._create_refund_voucher()
        self.assertEqual(refund.refund_move_id, move)
