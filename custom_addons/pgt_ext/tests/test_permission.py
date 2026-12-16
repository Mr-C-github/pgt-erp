from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPermissionNegative(TransactionCase):
    """权限负向验证：低权角色必须被拦住，而不是「界面上看不到按钮」就算数。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.approver = cls.env["res.users"].create({
            "name": "复核员", "login": "neg_approver",
            "group_ids": [(6, 0, [cls.env.ref("base.group_user").id,
                                  cls.env.ref("pgt_trade.group_approver").id])],
        })
        cls.sales = cls.env["res.users"].create({
            "name": "业务员", "login": "neg_sales",
            "group_ids": [(6, 0, [cls.env.ref("base.group_user").id])],
        })
        cls.customer = cls.env["res.partner"].create({"name": "权限测试客户"})
        cls.env["pgt.tax.rate"].create({
            "code": "8542320090", "name": "集成电路", "rate": 13.0, "date_from": "2026-01-01",
        })

    def _declaration(self):
        decl = self.env["pgt.export.declaration"].create({
            "partner_id": self.customer.id, "route": "a_self", "tolerance": 1.0,
            "line_ids": [(0, 0, {"product_name": "MCU", "hs_code": "8542320090",
                                 "qty": 1, "price_unit": 1000.0})],
        })
        self.env["pgt.input.invoice"].create({
            "declaration_id": decl.id, "number": "NEG-INV", "amount": 600.0, "tax_amount": 78.0,
        })
        self.env["pgt.fx.receipt"].create({
            "declaration_id": decl.id, "amount": 1000.0, "exchange_rate": 1.0,
        })
        return decl

    def test_sales_cannot_approve(self):
        decl = self._declaration()
        decl.action_submit()
        with self.assertRaises(UserError):
            decl.with_user(self.sales).action_approve()
        self.assertEqual(decl.approval_state, "submitted", "被拒后状态不得变化")

    def test_sales_cannot_reject_or_reset(self):
        decl = self._declaration()
        decl.action_submit()
        with self.assertRaises(UserError):
            decl.with_user(self.sales).action_reject()
        with self.assertRaises(UserError):
            decl.with_user(self.sales).action_reset_approval()

    def test_approver_can_approve(self):
        decl = self._declaration()
        decl.action_submit()
        decl.with_user(self.approver).action_approve()
        self.assertEqual(decl.approval_state, "approved")

    def test_unapproved_cannot_generate_refund(self):
        decl = self._declaration()
        with self.assertRaises(UserError):
            decl.with_user(self.sales).action_create_refund()

    def test_sales_cannot_post_depreciation(self):
        """固定资产只能由会计组动作，业务员无权限。"""
        journal = self.env["account.journal"].search([("type", "=", "general")], limit=1)
        account = self.env["account.account"].search([], limit=1)
        asset = self.env["pgt.asset"].create({
            "name": "示波器", "code": "NEG-ASSET-1", "cost": 1200.0, "useful_years": 1.0,
            "journal_id": journal.id, "expense_account_id": account.id,
            "accumulated_account_id": account.id,
        })
        with self.assertRaises(AccessError):
            asset.with_user(self.sales).action_activate()
