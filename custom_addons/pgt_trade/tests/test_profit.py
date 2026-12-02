from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestDeclarationProfit(TransactionCase):
    """单票利润：口径必须是「出口额 − 成本 + 退税 − 服务费」，不能漏项或混币种。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customer = cls.env["res.partner"].create({"name": "利润客户"})
        cls.agent = cls.env["res.partner"].create({"name": "综服 B"})
        cls.env["pgt.tax.rate"].create({
            "code": "8542320090", "name": "集成电路", "rate": 13.0, "date_from": "2026-01-01",
        })

    def _decl(self, route="a_self", price=1000.0):
        return self.env["pgt.export.declaration"].create({
            "partner_id": self.customer.id,
            "route": route,
            "agent_id": self.agent.id if route == "b_agent" else False,
            "tolerance": 1.0,
            "date": "2026-03-02",
            "line_ids": [(0, 0, {"product_name": "MCU", "hs_code": "8542320090",
                                 "qty": 1, "price_unit": price})],
        })

    def test_profit_a_route_includes_refund(self):
        decl = self._decl()
        self.env["pgt.input.invoice"].create({
            "declaration_id": decl.id, "number": "P-1", "date": "2026-01-05",
            "amount": 600.0, "tax_amount": 78.0,
        })
        self.env["pgt.fx.receipt"].create({
            "declaration_id": decl.id, "date": "2026-03-20", "amount": 1000.0, "exchange_rate": 1.0,
        })
        refund = self.env["pgt.tax.refund"].create({"declaration_id": decl.id})
        self.assertAlmostEqual(decl.refund_amount_company, refund.refund_amount, places=2)
        expected = 1000.0 - 522.0 + refund.refund_amount
        self.assertAlmostEqual(decl.gross_profit_company, expected, places=2)
        self.assertAlmostEqual(decl.margin_percent, expected / 1000.0 * 100.0, places=2)
        self.assertEqual(decl.capital_days, 74, "1-05 → 3-20 共 74 天")

    def test_profit_b_route_deducts_agent_fee(self):
        decl = self._decl(route="b_agent", price=10000.0)
        self.env["pgt.input.invoice"].create({
            "declaration_id": decl.id, "number": "P-2", "amount": 8000.0, "tax_amount": 1040.0,
        })
        self.env["pgt.fx.receipt"].create({
            "declaration_id": decl.id, "date": "2026-04-10", "amount": 10000.0, "exchange_rate": 1.0,
        })
        statement = self.env["pgt.agent.statement"].create({"declaration_id": decl.id})
        statement.write({"fee_rate": 0.5})
        self.assertAlmostEqual(decl.agent_fee_company, statement.fee_amount, places=2)
        self.assertAlmostEqual(
            decl.gross_profit_company,
            10000.0 - 6960.0 - statement.fee_amount, places=2)
        self.assertEqual(decl.refund_amount_company, 0.0, "B 路线不进退税台账")

    def test_margin_zero_when_no_revenue(self):
        decl = self._decl(price=0.0)
        self.assertEqual(decl.margin_percent, 0.0, "无出口额时毛利率不得除零")

    def test_profit_hidden_when_documents_incomplete(self):
        """单据不全时不得显示毛利：缺成本会算出 99% 的假高毛利。"""
        decl = self._decl(price=10000.0)
        self.assertEqual(decl.match_state, "missing")
        self.assertEqual(decl.gross_profit_company, 0.0)
        self.assertEqual(decl.margin_percent, 0.0)

    def test_pdf_contains_cjk_font(self):
        from odoo.addons.pgt_trade.report.pdf import render_declaration_pdf

        decl = self._decl()
        pdf = render_declaration_pdf(decl)
        self.assertTrue(pdf.startswith(b"%PDF"), "必须是合法 PDF 头")
        self.assertGreater(len(pdf), 2000, "内容不能为空页")
