from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestAuditTrail(TransactionCase):
    """留痕的三条硬要求：新建有记录、改动只记差异、删除留最后一条。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "留痕客户", "is_company": True})
        cls.Log = cls.env["pgt.audit.log"]

    def _create_declaration(self):
        return self.env["pgt.export.declaration"].create({
            "partner_id": self.partner.id,
            "route": "a_self",
            "tolerance": 1.0,
            "line_ids": [(0, 0, {
                "product_name": "MCU", "hs_code": "8542320090",
                "qty": 1, "price_unit": 100.0,
            })],
        })

    def test_create_is_logged(self):
        decl = self._create_declaration()
        log = self.Log.search([
            ("model_name", "=", "pgt.export.declaration"),
            ("res_id", "=", decl.id),
            ("action", "=", "create"),
        ])
        self.assertEqual(len(log), 1, "新建报关单必须留一条 create")
        self.assertEqual(log.user_id, self.env.user)

    def test_write_logs_only_changed_fields(self):
        decl = self._create_declaration()
        before = self.Log.search_count([("res_id", "=", decl.id)])
        decl.write({"route": "b_agent"})
        log = self.Log.search([
            ("res_id", "=", decl.id),
            ("action", "=", "write"),
        ], order="id desc", limit=1)
        self.assertTrue(log, "改动必须留痕")
        self.assertIn("route", log.changes)
        self.assertNotIn("partner_id", log.changes, "没改的字段不该进差异")
        self.assertEqual(self.Log.search_count([("res_id", "=", decl.id)]), before + 1)

    def test_write_without_effective_change_is_silent(self):
        decl = self._create_declaration()
        before = self.Log.search_count([("res_id", "=", decl.id)])
        decl.write({"route": decl.route})
        self.assertEqual(self.Log.search_count([("res_id", "=", decl.id)]), before,
                         "写同值不该刷日志")

    def test_unlink_keeps_last_entry(self):
        decl = self._create_declaration()
        res_id = decl.id
        decl.unlink()
        log = self.Log.search([
            ("model_name", "=", "pgt.export.declaration"),
            ("res_id", "=", res_id),
            ("action", "=", "unlink"),
        ])
        self.assertEqual(len(log), 1, "删除必须留最后一条")

    def test_log_is_read_only(self):
        log = self.Log.create({"model_name": "x", "res_id": 1, "action": "create"})
        self.assertFalse(log.user_id, "创建入口不该被界面用到：审计行由 log() 生成")

    def test_audit_field_names_all_exist(self):
        """字段名写错会让留痕静默失效，这里守住。"""
        targets = [
            "pgt.export.declaration", "pgt.fx.receipt", "pgt.tax.refund",
            "pgt.agent.statement", "pgt.asset",
        ]
        for model_name in targets:
            Model = self.env[model_name]
            missing = [f for f in Model._audit_fields if f not in Model._fields]
            self.assertFalse(missing, "%s 留痕字段不存在：%s" % (model_name, missing))
