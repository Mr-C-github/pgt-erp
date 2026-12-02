import base64

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

CSV_OK = (
    "报关单号,申报日期,品名,HS编码,数量,单价,批次\n"
    "EXP-CSV-1,2026-06-01,MCU,8542320090,2,500,DC2401\n"
    "EXP-CSV-1,2026-06-01,FLASH,8542320091,1,300,DC2402\n"
    "EXP-CSV-2,2026-06-02,电容,8532240000,10,2,\n"
)


@tagged("post_install", "-at_install")
class TestDeclarationImport(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "HK 客户", "is_company": True})
        cls.agent = cls.env["res.partner"].create({"name": "综服 A", "is_company": True})

    def _wizard(self, content, **overrides):
        vals = {
            "csv_file": base64.b64encode(content.encode("utf-8")),
            "partner_id": self.partner.id,
            "route": "a_self",
        }
        vals.update(overrides)
        return self.env["pgt.declaration.import"].create(vals)

    def test_group_rows_by_declaration(self):
        wizard = self._wizard(CSV_OK)
        wizard.action_import()
        decls = self.env["pgt.export.declaration"].search([("name", "like", "EXP-CSV-%")])
        self.assertEqual(len(decls), 2, "同号两行应合成一张报关单")
        first = decls.filtered(lambda d: d.name == "EXP-CSV-1")
        self.assertEqual(len(first.line_ids), 2)
        self.assertEqual(first.declaration_amount, 1300.0)
        self.assertEqual(first.line_ids.filtered(lambda l: l.lot_ref == "DC2401").qty, 2)

    def test_b_route_requires_agent(self):
        wizard = self._wizard(CSV_OK, route="b_agent")
        with self.assertRaises(UserError):
            wizard.action_import()

    def test_bad_columns_rejected(self):
        wizard = self._wizard("单号,品名\nX,MCU\n")
        with self.assertRaises(UserError):
            wizard.action_import()

    def test_bad_number_rejected(self):
        wizard = self._wizard(
            "报关单号,申报日期,品名,HS编码,数量,单价,批次\n"
            "EXP-CSV-3,2026-06-01,MCU,8542320090,abc,1,\n"
        )
        with self.assertRaises(UserError):
            wizard.action_import()
