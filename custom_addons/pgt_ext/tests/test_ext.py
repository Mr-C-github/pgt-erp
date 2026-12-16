import base64
import csv
import io

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


def _csv_bytes(rows, headers):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(row)
    return base64.b64encode(buf.getvalue().encode('utf-8'))


@tagged("post_install", "-at_install")
class TestExt(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # 复核动作现在有 Python 层群组守卫，测试账号必须先拿到复核组
        cls.env.user.group_ids = [(4, cls.env.ref("pgt_trade.group_approver").id)]
        cls.customer = cls.env["res.partner"].create({"name": "测试客户", "is_company": True})
        cls.env["pgt.tax.rate"].create({
            "code": "8542320090", "name": "集成电路", "rate": 13.0, "date_from": "2026-01-01",
        })

    def _declaration(self):
        decl = self.env["pgt.export.declaration"].create({
            "partner_id": self.customer.id,
            "route": "a_self",
            "tolerance": 1.0,
            "line_ids": [(0, 0, {
                "product_name": "MCU", "hs_code": "8542320090", "qty": 1, "price_unit": 1000.0,
            })],
        })
        self.env["pgt.input.invoice"].create({
            "declaration_id": decl.id, "number": "INV-1", "amount": 600.0, "tax_amount": 78.0,
        })
        self.env["pgt.fx.receipt"].create({
            "declaration_id": decl.id, "amount": 1000.0, "exchange_rate": 1.0,
        })
        return decl

    def test_approval_gates_refund(self):
        decl = self._declaration()
        with self.assertRaises(UserError):
            decl.action_create_refund()
        decl.action_submit()
        self.assertEqual(decl.approval_state, "submitted")
        decl.action_approve()
        self.assertEqual(decl.approval_state, "approved")
        decl.action_create_refund()
        self.assertTrue(self.env["pgt.tax.refund"].search_count(
            [("declaration_id", "=", decl.id)]))

    def test_submit_blocked_when_documents_missing(self):
        decl = self.env["pgt.export.declaration"].create({
            "partner_id": self.customer.id, "route": "a_self",
            "line_ids": [(0, 0, {"product_name": "X", "hs_code": "8542320090", "qty": 1, "price_unit": 10.0})],
        })
        with self.assertRaises(UserError):
            decl.action_submit()

    def test_bank_import_and_dedup(self):
        journal = self.env["account.journal"].search([("type", "=", "bank")], limit=1)
        if not journal:
            journal = self.env["account.journal"].create({
                "name": "测试银行", "code": "TBNK", "type": "bank",
            })
        before = self.env["account.bank.statement.line"].search_count(
            [("journal_id", "=", journal.id)])
        payload = _csv_bytes(
            [["2026-06-01", "收到货款", "12500.00", "测试客户", "SN001"],
             ["2026-06-02", "支付运费", "-300.00", "", "SN002"]],
            ["date", "label", "amount", "partner", "ref"],
        )
        wizard = self.env["pgt.bank.import"].create({
            "journal_id": journal.id, "attachment": payload,
        })
        wizard.action_import()
        Line = self.env["account.bank.statement.line"]
        self.assertEqual(Line.search_count([("journal_id", "=", journal.id)]), before + 2)
        # 再导一次应全部跳过
        wizard2 = self.env["pgt.bank.import"].create({
            "journal_id": journal.id, "attachment": payload,
        })
        wizard2.action_import()
        self.assertEqual(Line.search_count([("journal_id", "=", journal.id)]), before + 2)

    def test_fx_rate_import_converts_central_parity(self):
        payload = _csv_bytes([["2020-01-02", "USD", "876.00"]], ["date", "currency", "central_rate"])
        self.env["pgt.fx.rate.import"].create({"attachment": payload}).action_import()
        rate = self.env["res.currency.rate"].search([
            ("currency_id.name", "=", "USD"), ("name", "=", "2020-01-02"),
        ], limit=1)
        self.assertTrue(rate, "汇率必须落库")
        self.assertAlmostEqual(rate.rate, 100.0 / 876.0, places=6)

    def test_cn_invoice_number_validation(self):
        inv = self.env["pgt.cn.invoice"].create({
            "partner_id": self.customer.id, "amount": 1000.0, "tax_amount": 130.0,
        })
        self.assertNotEqual(inv.name, "/", "流水号必须自动生成")
        with self.assertRaises(UserError):
            inv.write({"invoice_no": "123"})
        inv.write({"invoice_no": "26112000000012345678"})
        inv.action_issue()
        self.assertEqual(inv.state, "issued")
        self.assertEqual(inv.total_amount, 1130.0)

    def test_document_attachment_binding(self):
        attachment = self.env["ir.attachment"].create({"name": "提单.pdf", "datas": b"ZmlsZQ=="})
        doc = self.env["pgt.document"].create({
            "name": "测试提单", "doc_type": "bl", "attachment_ids": [(6, 0, attachment.ids)],
        })
        self.assertEqual(attachment.res_model, "pgt.document")
        self.assertEqual(attachment.res_id, doc.id)
        self.assertEqual(doc.attachment_count, 1)

    def test_customs_receipt_import(self):
        decl = self._declaration()
        payload = _csv_bytes([[decl.name, "R-001", "2026-06-05", "已放行"]],
                             ["declaration", "receipt_no", "date", "status"])
        self.env["pgt.customs.import"].create({"attachment": payload}).action_import()
        receipt = self.env["pgt.customs.receipt"].search([("receipt_no", "=", "R-001")])
        self.assertEqual(receipt.status, "released")
        self.assertEqual(receipt.declaration_id, decl)
