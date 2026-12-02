import base64
import csv
import io

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


def _csv(rows, headers):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    return base64.b64encode(buf.getvalue().encode("utf-8"))


@tagged("post_install", "-at_install")
class TestOpeningImport(TransactionCase):
    """期初数据导入：四类数据都要能落库，且重复导入不产生重复档案。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.journal = cls.env["account.journal"].search([("type", "=", "general")], limit=1)
        cls.receivable = cls.env["account.account"].search(
            [("account_type", "=", "asset_receivable")], limit=1)
        cls.payable = cls.env["account.account"].search(
            [("account_type", "=", "liability_payable")], limit=1)
        cls.counterpart = cls.env["account.account"].search(
            [("account_type", "=", "equity")], limit=1) or cls.receivable

    def _wizard(self, data_type, rows, headers, **extra):
        vals = {"data_type": data_type, "attachment": _csv(rows, headers)}
        vals.update(extra)
        return self.env["pgt.opening.import"].create(vals)

    def test_import_partners_with_roles(self):
        wiz = self._wizard(
            "partner",
            [["期初客户 A", "客户", "91310000XXXX", "021-1", "a@example.com", "上海"],
             ["期初供应商 B", "供应商", "", "", "", ""],
             ["两栖 C", "两者", "", "", "", ""]],
            ["名称", "类型", "税号", "电话", "邮箱", "地址"],
        )
        wiz.action_import()
        Partner = self.env["res.partner"]
        a = Partner.search([("name", "=", "期初客户 A")])
        b = Partner.search([("name", "=", "期初供应商 B")])
        c = Partner.search([("name", "=", "两栖 C")])
        self.assertEqual(a.customer_rank, 1)
        self.assertEqual(a.supplier_rank, 0)
        self.assertEqual(a.vat, "91310000XXXX")
        self.assertEqual(b.supplier_rank, 1)
        self.assertEqual((c.customer_rank, c.supplier_rank), (1, 1))
        # 重复导入必须跳过
        self._wizard("partner", [["期初客户 A", "客户", "", "", "", ""]],
                     ["名称", "类型", "税号", "电话", "邮箱", "地址"]).action_import()
        self.assertEqual(Partner.search_count([("name", "=", "期初客户 A")]), 1)

    def test_import_products(self):
        self._wizard(
            "product",
            [["STM32F103", "IC-001", "12.50", "9.80", "商品", "8542320090"],
             ["焊接服务", "SVC-001", "50", "0", "服务", ""]],
            ["名称", "编码", "售价", "成本", "类型", "HS编码"],
        ).action_import()
        Product = self.env["product.template"]
        chip = Product.search([("default_code", "=", "IC-001")])
        svc = Product.search([("default_code", "=", "SVC-001")])
        self.assertEqual(chip.list_price, 12.5)
        self.assertEqual(chip.standard_price, 9.8)
        self.assertTrue(chip.is_storable, "商品类必须可入库")
        self.assertEqual(svc.type, "service")

    def test_import_stock_sets_quant(self):
        product = self.env["product.product"].create({
            "name": "期初物料", "default_code": "IC-OPEN-1", "type": "consu", "is_storable": True,
        })
        location = self.env["stock.location"].search([("usage", "=", "internal")], limit=1)
        self._wizard(
            "stock", [["IC-OPEN-1", "120", "3.5", location.name]],
            ["编码", "数量", "成本", "库位"], location_id=location.id,
        ).action_import()
        quant = self.env["stock.quant"].search([
            ("product_id", "=", product.id), ("location_id", "=", location.id)])
        self.assertEqual(quant.quantity, 120.0)

    def test_import_ar_ap_posts_entry(self):
        partner = self.env["res.partner"].create({"name": "期初往来 D"})
        self._wizard(
            "ar_ap",
            [["期初往来 D", "应收", "5000", "2026-01-31", "去年货款"],
             ["期初往来 D", "应付", "2000", "2026-01-31", "去年采购"]],
            ["往来单位", "方向", "金额", "到期日", "摘要"],
            journal_id=self.journal.id,
            receivable_account_id=self.receivable.id,
            payable_account_id=self.payable.id,
            counterpart_account_id=self.counterpart.id,
        ).action_import()
        moves = self.env["account.move"].search([("partner_id", "=", partner.id)])
        self.assertEqual(len(moves), 2)
        self.assertTrue(all(m.state == "posted" for m in moves), "期初分录必须已过账")
        self.assertAlmostEqual(sum(m.line_ids.filtered(
            lambda l: l.account_id == self.receivable).balance for m in moves), 5000.0, places=2)

    def test_missing_columns_rejected(self):
        with self.assertRaises(UserError):
            self._wizard("stock", [["IC-X", "1"]], ["名称"]).action_import()
