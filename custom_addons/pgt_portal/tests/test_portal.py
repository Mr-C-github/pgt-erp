from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPortalAccess(TransactionCase):
    """门户隔离：A 客户不得看到 B 客户的报关单，token 可豁免登录。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["pgt.tax.rate"].create({
            "code": "8542329900", "name": "集成电路", "rate": 13.0, "date_from": "2026-01-01",
        })
        cls.partner_a = cls.env["res.partner"].create({"name": "门户客户 A", "is_company": True})
        cls.partner_b = cls.env["res.partner"].create({"name": "门户客户 B", "is_company": True})
        cls.user_a = cls.env["res.users"].create({
            "name": "门户用户 A", "login": "portal_test_a", "password": "Portal@2026",
            "group_ids": [(6, 0, [cls.env.ref("base.group_portal").id])],
            "partner_id": cls.partner_a.id,
        })
        cls.decl_a = cls.env["pgt.export.declaration"].create({
            "partner_id": cls.partner_a.id, "route": "a_self", "tolerance": 1.0,
            "line_ids": [(0, 0, {"product_name": "MCU", "hs_code": "8542320090",
                                 "qty": 1, "price_unit": 500.0})],
        })
        cls.decl_b = cls.env["pgt.export.declaration"].create({
            "partner_id": cls.partner_b.id, "route": "a_self", "tolerance": 1.0,
            "line_ids": [(0, 0, {"product_name": "DSP", "hs_code": "8542320090",
                                 "qty": 1, "price_unit": 900.0})],
        })

    def test_portal_rule_limits_records(self):
        visible = self.env["pgt.export.declaration"].with_user(self.user_a).search([])
        self.assertIn(self.decl_a, visible)
        self.assertNotIn(self.decl_b, visible, "门户用户不得看到别家单证")

    def test_portal_user_cannot_write(self):
        from odoo.exceptions import AccessError
        with self.assertRaises(AccessError):
            self.decl_a.with_user(self.user_a).write({"tolerance": 50.0})

    def test_access_url_computed(self):
        self.assertEqual(self.decl_a.access_url, "/my/declarations/%s" % self.decl_a.id)

    def test_token_generated_on_demand(self):
        token = self.decl_a._portal_ensure_token()
        self.assertTrue(token)
        self.assertEqual(self.decl_a.access_token, token)

    def test_token_is_unique_per_record(self):
        a = self.decl_a._portal_ensure_token()
        b = self.decl_b._portal_ensure_token()
        self.assertNotEqual(a, b, "两张单证不得共用同一个分享 token")

    def test_token_regenerate_invalidates_old(self):
        old = self.decl_a._portal_ensure_token()
        self.decl_a.action_portal_regenerate_access_token()
        self.assertNotEqual(self.decl_a.access_token, old)

    def test_portal_values_hide_cost_and_profit(self):
        """门户只暴露客户该看的字段：成本、毛利、发票明细一律不出。"""
        values = self.decl_a._portal_declaration_values()
        for leaked in ("cost_amount_company", "gross_profit_company", "margin_percent"):
            self.assertNotIn(leaked, values)
        self.assertEqual(values["name"], self.decl_a.name)
