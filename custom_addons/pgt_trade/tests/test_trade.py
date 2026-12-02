from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestExportDeclarationMatch(TransactionCase):
    """三单匹配：两条判据各自独立，不能合并成「三者相等」。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer = cls.env["res.partner"].create({"name": "HK 客户", "is_company": True})
        cls.agent = cls.env["res.partner"].create({"name": "综服 A", "is_company": True})
        cls.hs = "8542320090"
        cls.env["pgt.tax.rate"].create(
            {"code": cls.hs, "name": "集成电路", "rate": 13.0, "date_from": "2026-01-01"}
        )

    def _declaration(self, route="a_self", price=1000.0, qty=1.0):
        return self.env["pgt.export.declaration"].create(
            {
                "partner_id": self.customer.id,
                "route": route,
                "agent_id": self.agent.id if route == "b_agent" else False,
                "date": "2026-06-01",
                "line_ids": [
                    (
                        0,
                        0,
                        {"product_name": "MCU", "hs_code": self.hs, "qty": qty, "price_unit": price},
                    )
                ],
            }
        )

    def _invoice(self, decl, amount=900.0, tax=100.0):
        return self.env["pgt.input.invoice"].create(
            {"declaration_id": decl.id, "number": "INV-001", "amount": amount, "tax_amount": tax}
        )

    def _receipt(self, decl, amount):
        return self.env["pgt.fx.receipt"].create(
            {"declaration_id": decl.id, "amount": amount, "exchange_rate": 1.0}
        )

    def test_missing_when_any_document_absent(self):
        decl = self._declaration()
        self.assertEqual(decl.match_state, "missing")
        self._invoice(decl)
        self.assertEqual(decl.match_state, "missing", "缺收汇应仍判单据不全")

    def test_mismatch_when_receipt_below_tolerance(self):
        decl = self._declaration()
        self._invoice(decl)
        self._receipt(decl, 900.0)  # 差 10%，容差 1%
        self.assertEqual(decl.match_state, "mismatch")

    def test_matched_within_tolerance(self):
        decl = self._declaration()
        self._invoice(decl, amount=900.0, tax=100.0)
        self._receipt(decl, 995.0)  # 差 0.5%，在 1% 容差内
        self.assertEqual(decl.match_state, "matched")

    def test_mismatch_when_cost_above_declared(self):
        decl = self._declaration(price=1000.0)
        self._invoice(decl, amount=1200.0, tax=100.0)
        self._receipt(decl, 1000.0)
        self.assertEqual(decl.match_state, "mismatch", "购进成本高于售价说明台账录错")


@tagged("post_install", "-at_install")
class TestTaxRefund(TransactionCase):
    """A 路线：计税基数是购进成本，不是出口售价。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer = cls.env["res.partner"].create({"name": "HK 客户", "is_company": True})
        cls.hs = "8542320090"
        cls.env["pgt.tax.rate"].create(
            {"code": cls.hs, "name": "集成电路", "rate": 13.0, "date_from": "2026-01-01"}
        )
        cls.decl = cls.env["pgt.export.declaration"].create(
            {
                "partner_id": cls.customer.id,
                "route": "a_self",
                "date": "2026-06-01",
                "line_ids": [
                    (0, 0, {"product_name": "MCU", "hs_code": cls.hs, "qty": 1, "price_unit": 1000.0})
                ],
                "input_invoice_ids": [
                    (0, 0, {"number": "INV-9", "amount": 800.0, "tax_amount": 92.0})
                ],
                "fx_receipt_ids": [(0, 0, {"amount": 1000.0, "exchange_rate": 1.0})],
            }
        )

    def test_refund_base_is_cost_not_price(self):
        refund = self.env["pgt.tax.refund"].create({"declaration_id": self.decl.id})
        self.assertEqual(refund.tax_base, 708.0, "计税金额应为不含税购进额 800-92")
        self.assertAlmostEqual(refund.refund_amount, 708.0 * 0.13, places=2)
        self.assertNotEqual(refund.tax_base, 1000.0, "不得按出口售价计税")

    def test_refund_guarded_by_match_state(self):
        decl = self.decl.copy({"fx_receipt_ids": [(5, 0, 0)]})
        with self.assertRaises(UserError):
            decl.action_create_refund()

    def test_refund_state_flow(self):
        refund = self.env["pgt.tax.refund"].create({"declaration_id": self.decl.id})
        refund.action_confirm()
        self.assertEqual(refund.state, "confirmed")
        refund.action_mark_filed()
        self.assertEqual(refund.state, "filed")
        refund.action_mark_received()
        self.assertEqual(refund.state, "received")


@tagged("post_install", "-at_install")
class TestAgentStatement(TransactionCase):
    """B 路线：服务费与差额，差额超容差落「有争议」。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer = cls.env["res.partner"].create({"name": "HK 客户", "is_company": True})
        cls.agent = cls.env["res.partner"].create({"name": "综服 A", "is_company": True})
        cls.hs = "8542320090"
        cls.env["pgt.tax.rate"].create(
            {"code": cls.hs, "name": "集成电路", "rate": 13.0, "date_from": "2026-01-01"}
        )

    def _declaration(self, route="b_agent"):
        return self.env["pgt.export.declaration"].create(
            {
                "partner_id": self.customer.id,
                "route": route,
                "agent_id": self.agent.id,
                "date": "2026-06-01",
                "tolerance": 1.0,
                "line_ids": [
                    (0, 0, {"product_name": "MCU", "hs_code": self.hs, "qty": 1, "price_unit": 10000.0})
                ],
            }
        )

    def test_fee_and_net_amounts(self):
        statement = self.env["pgt.agent.statement"].create(
            {"declaration_id": self._declaration().id, "fee_rate": 0.5}
        )
        self.assertEqual(statement.export_amount, 10000.0)
        self.assertEqual(statement.fee_amount, 50.0)
        self.assertEqual(statement.expected_net, 9950.0)
        self.assertTrue(statement.name.startswith("STL") or statement.name != "/", "应自动取号")

    def test_statement_rejected_on_self_route(self):
        decl = self._declaration(route="a_self")
        with self.assertRaises(UserError):
            decl.action_create_statement()

    def test_reconcile_ok_within_tolerance(self):
        statement = self.env["pgt.agent.statement"].create({"declaration_id": self._declaration().id})
        statement.received_amount = 9945.0
        statement.action_reconcile()
        self.assertEqual(statement.state, "reconciled")

    def test_reconcile_disputed_keeps_state(self):
        statement = self.env["pgt.agent.statement"].create({"declaration_id": self._declaration().id})
        statement.received_amount = 9000.0  # 差额 950，远超 1%
        result = statement.action_reconcile()
        self.assertEqual(statement.state, "disputed")
        self.assertEqual(result.get("tag"), "display_notification", "争议应提示而不是抛异常丢状态")
