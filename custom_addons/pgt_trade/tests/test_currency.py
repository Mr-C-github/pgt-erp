from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestForeignCurrencyMatch(TransactionCase):
    """外币报关单：匹配与计税必须换算到本位币，不能直接相减（2026-12-02 回归）。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.usd = cls.env["res.currency"].search([("name", "=", "USD")], limit=1)
        cls.usd.active = True
        cls.company = cls.env.company
        cls.company_currency = cls.company.currency_id
        cls.date = "2026-06-01"
        # 汇率按当天实际生效值取，避免与库里已有汇率撞唯一约束
        cls.usd_per_unit = cls.usd._convert(1.0, cls.company_currency, cls.company, cls.date)
        cls.hs = "8542320090"
        cls.env["pgt.tax.rate"].create(
            {"code": cls.hs, "name": "集成电路", "rate": 13.0, "date_from": "2026-01-01"}
        )
        cls.customer = cls.env["res.partner"].create({"name": "USD 客户", "is_company": True})

    def _usd_declaration(self, price=1000.0, tolerance=1.0):
        return self.env["pgt.export.declaration"].create(
            {
                "partner_id": self.customer.id,
                "route": "a_self",
                "currency_id": self.usd.id,
                "date": self.date,
                "tolerance": tolerance,
                "line_ids": [
                    (0, 0, {"product_name": "MCU", "hs_code": self.hs, "qty": 1, "price_unit": price})
                ],
            }
        )

    def test_usd_amounts_converted_to_company_currency(self):
        decl = self._usd_declaration(price=1000.0)
        self.assertEqual(decl.declaration_amount, 1000.0, "展示字段保留报关币种")
        self.assertAlmostEqual(
            decl.declaration_amount_company,
            self.usd._convert(1000.0, self.company_currency, self.company, self.date),
            places=2,
            msg="本位币金额应按汇率折算",
        )

    def test_usd_receipt_matches_in_company_currency(self):
        decl = self._usd_declaration(price=1000.0)
        self.env["pgt.input.invoice"].create(
            {"declaration_id": decl.id, "number": "INV-USD", "amount": 5000.0, "tax_amount": 650.0}
        )
        self.env["pgt.fx.receipt"].create(
            {"declaration_id": decl.id, "amount": 1000.0, "exchange_rate": self.usd_per_unit}
        )
        self.assertEqual(decl.match_state, "matched", "全额收汇应判三单匹配，不因币种误判")

    def test_usd_refund_uses_company_currency(self):
        decl = self._usd_declaration(price=1000.0)
        self.env["pgt.input.invoice"].create(
            {"declaration_id": decl.id, "number": "INV-USD", "amount": 5000.0, "tax_amount": 650.0}
        )
        self.env["pgt.fx.receipt"].create(
            {"declaration_id": decl.id, "amount": 1000.0, "exchange_rate": self.usd_per_unit}
        )
        refund = self.env["pgt.tax.refund"].create({"declaration_id": decl.id})
        self.assertEqual(refund.currency_id, self.company_currency, "退税台账必须是本位币口径")
        self.assertEqual(refund.tax_base, 4350.0, "计税基数为不含税购进额 5000-650")
        self.assertAlmostEqual(refund.refund_amount, 4350.0 * 0.13, places=2)

    def test_usd_invoice_converted(self):
        decl = self._usd_declaration()
        inv = self.env["pgt.input.invoice"].create(
            {
                "declaration_id": decl.id,
                "currency_id": self.usd.id,
                "number": "INV-FX",
                "date": self.date,
                "amount": 100.0,
                "tax_amount": 13.0,
            }
        )
        self.assertAlmostEqual(
            inv.net_amount_company,
            self.usd._convert(87.0, self.company_currency, self.company, self.date),
            places=2,
        )
        self.assertAlmostEqual(
            inv.amount_company,
            self.usd._convert(100.0, self.company_currency, self.company, self.date),
            places=2,
        )
