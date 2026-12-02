from datetime import date, timedelta

from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestPgtIndustry(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Product = cls.env['product.product']
        cls.Lot = cls.env['stock.lot']
        cls.p1 = cls.Product.create({'name': 'STM32F103C8T6', 'type': 'consu', 'tracking': 'lot'})
        cls.p2 = cls.Product.create({'name': 'GD32F103C8T6', 'type': 'consu', 'tracking': 'lot'})
        cls.p1.product_tmpl_id.shelf_life_days = 730

    def test_date_code_expiry(self):
        """DateCode 2408 + 730 天 = 2024 年第 8 周 + 两年。"""
        lot = self.Lot.create({'name': 'LOT-2408', 'product_id': self.p1.id, 'date_code': '2408'})
        self.assertFalse(lot.expiry_date)
        lot.action_compute_expiry()
        expected = date(2024, 1, 1) + timedelta(weeks=7) + timedelta(days=730)
        self.assertEqual(lot.expiry_date, expected)

    def test_date_code_invalid_is_skipped(self):
        """解析不出四位数字时不许猜，有效期保持为空。"""
        for idx, bad in enumerate(('ABC', '24081', '2499', '')):
            lot = self.Lot.create({'name': 'LOT-%d' % idx, 'product_id': self.p1.id, 'date_code': bad})
            lot.action_compute_expiry()
            self.assertFalse(lot.expiry_date, '无效 DateCode %r 不应推出有效期' % bad)

    def test_expired_flag(self):
        lot = self.Lot.create({
            'name': 'LOT-OLD', 'product_id': self.p1.id,
            'expiry_date': date.today() - timedelta(days=1),
        })
        self.assertTrue(lot.is_expired)
        self.assertLess(lot.days_to_expiry, 0)

    def test_alternative_unique_and_reverse(self):
        Alt = self.env['pgt.product.alternative']
        alt = Alt.create({
            'product_tmpl_id': self.p1.product_tmpl_id.id,
            'alternative_tmpl_id': self.p2.product_tmpl_id.id,
            'relation_type': 'pin2pin',
        })
        alt.action_create_reverse()
        reverse = Alt.search([
            ('product_tmpl_id', '=', self.p2.product_tmpl_id.id),
            ('alternative_tmpl_id', '=', self.p1.product_tmpl_id.id),
        ])
        self.assertEqual(len(reverse), 1)
        alt.action_create_reverse()
        self.assertEqual(Alt.search_count([
            ('product_tmpl_id', 'in', (self.p1.product_tmpl_id.id, self.p2.product_tmpl_id.id)),
        ]), 2, '反向关系不应重复生成')

    def test_iqc_pass_gate(self):
        iqc = self.env['pgt.iqc.order'].create({
            'partner_id': self.env['res.partner'].create({'name': 'SuppA'}).id,
            'line_ids': [(0, 0, {
                'product_id': self.p1.id, 'checked_qty': 10, 'defect_qty': 0,
            })],
        })
        with self.assertRaises(Exception):
            iqc.action_pass()
        iqc.line_ids.result = 'pass'
        iqc.action_pass()
        self.assertEqual(iqc.state, 'passed')
        self.assertEqual(iqc.pass_rate, 100.0)

    def test_aging_fields_exist(self):
        Quant = self.env['stock.quant']
        for f in ('age_days', 'aging_bucket', 'stock_value'):
            self.assertIn(f, Quant._fields)
