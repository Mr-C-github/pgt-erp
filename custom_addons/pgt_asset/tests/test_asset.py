from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestAsset(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.journal = cls.env["account.journal"].search([("type", "=", "general")], limit=1)
        accounts = cls.env["account.account"].search([("account_type", "=", "expense")], limit=1)
        if not accounts:
            accounts = cls.env["account.account"].search([], limit=1)
        cls.expense = accounts
        cls.accumulated = cls.env["account.account"].search(
            [("account_type", "=", "asset_fixed")], limit=1) or accounts

    def _asset(self, cost=12000.0, years=5.0, date="2026-01-15"):
        return self.env["pgt.asset"].create({
            "name": "示波器", "code": "FA-TEST-001", "cost": cost,
            "useful_years": years, "acquisition_date": date, "salvage_rate": 0.0,
            "journal_id": self.journal.id,
            "expense_account_id": self.expense.id,
            "accumulated_account_id": self.accumulated.id,
        })

    def test_monthly_depreciation_and_book_value(self):
        asset = self._asset(cost=12000.0, years=5.0)
        self.assertAlmostEqual(asset.monthly_depreciation, 200.0, places=2)
        asset.action_activate()
        self.assertEqual(asset.state, "running")
        asset.action_run_depreciation()
        self.assertGreater(asset.accumulated, 0.0)
        self.assertAlmostEqual(asset.book_value, asset.cost - asset.accumulated, places=2)
        for line in asset.depreciation_line_ids:
            self.assertTrue(line.move_id, "折旧必须生成凭证")

    def test_depreciation_is_idempotent(self):
        asset = self._asset()
        asset.action_activate()
        asset.action_run_depreciation()
        count = len(asset.depreciation_line_ids)
        asset.action_run_depreciation()
        self.assertEqual(len(asset.depreciation_line_ids), count, "重复计提不得新增明细")

    def test_activate_requires_accounts(self):
        asset = self._asset()
        asset.write({"expense_account_id": False})
        with self.assertRaises(Exception):
            asset.action_activate()
