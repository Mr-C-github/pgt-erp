from odoo.tests import TransactionCase, tagged
from odoo.exceptions import UserError


@tagged("post_install", "-at_install")
class TestIntercompanyDeal(TransactionCase):
    """对开单的核心承诺：两张票同币种同金额，内部往来能对冲干净。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Deal = cls.env["pgt.intercompany.deal"]
        cls.seller = cls.env.company
        cls.buyer = cls.env["res.company"].search(
            [("id", "!=", cls.seller.id)], limit=1)
        if not cls.buyer:
            cls.buyer = cls.env["res.company"].create({"name": "离岸测试主体"})
            cls.env["account.chart.template"].try_loading(
                "generic_coa", company=cls.buyer, install_demo=False)
        cls.partner = cls.env["res.partner"].create({"name": "集团外客户", "is_company": True})

    def _deal(self, amount=1000.0, currency=None, **extra):
        vals = {
            "seller_company_id": self.seller.id,
            "buyer_company_id": self.buyer.id,
            "trade_currency_id": (currency or self.seller.currency_id).id,
            "amount": amount,
            "date": "2026-06-15",
            "resale_price": amount * 1.2,
        }
        vals.update(extra)
        return self.Deal.create(vals)

    def test_same_company_is_rejected(self):
        with self.assertRaises(UserError):
            self.Deal.create({
                "seller_company_id": self.seller.id,
                "buyer_company_id": self.seller.id,
                "trade_currency_id": self.seller.currency_id.id,
                "amount": 100.0,
            })

    def test_company_amounts_use_each_own_currency(self):
        deal = self._deal(amount=1000.0, currency=self.seller.currency_id)
        self.assertAlmostEqual(deal.seller_amount_company, 1000.0, places=2)
        # 买方本位币不同时必须按买方口径折算，不能照抄卖方金额
        expected = self.seller.currency_id._convert(
            1000.0, self.buyer.currency_id, self.buyer, deal.date)
        self.assertAlmostEqual(deal.buyer_amount_company, expected, places=2)

    def test_margin_follows_resale_price(self):
        deal = self._deal(amount=1000.0)
        self.assertAlmostEqual(deal.margin_amount, 200.0, places=2)
        self.assertAlmostEqual(deal.margin_percent, 20.0, places=2)

    def test_create_and_post_both_moves(self):
        deal = self._deal(amount=1000.0)
        deal.action_post()
        self.assertEqual(deal.state, "posted")
        sale, purchase = deal.seller_move_id, deal.purchase_move_id
        self.assertEqual(sale.move_type, "out_invoice")
        self.assertEqual(purchase.move_type, "in_invoice")
        self.assertEqual(sale.company_id, self.seller)
        self.assertEqual(purchase.company_id, self.buyer)
        self.assertEqual(sale.state, "posted")
        self.assertEqual(purchase.state, "posted")
        # 两张票的往来单位互为对方主体
        self.assertEqual(sale.partner_id, self.buyer.partner_id)
        self.assertEqual(purchase.partner_id, self.seller.partner_id)
        # 金额与币种只允许一个口径
        self.assertAlmostEqual(sale.amount_total, purchase.amount_total, places=2)

    def test_move_lines_hit_the_right_account_type(self):
        """发票行必须落在收入/成本科目上，落到空科目会让合并成本恒为 0。"""
        deal = self._deal(amount=600.0)
        deal.action_post()
        sale_line = deal.seller_move_id.line_ids.filtered(
            lambda line: line.display_type == "product")
        purchase_line = deal.purchase_move_id.line_ids.filtered(
            lambda line: line.display_type == "product")
        self.assertIn(sale_line.account_id.account_type, ("income", "income_other"))
        self.assertIn(purchase_line.account_id.account_type,
                      ("expense", "expense_direct_cost"))

    def test_moves_are_not_duplicated(self):
        deal = self._deal(amount=500.0)
        deal.action_create_moves()
        first = (deal.seller_move_id.id, deal.purchase_move_id.id)
        deal.action_create_moves()
        self.assertEqual((deal.seller_move_id.id, deal.purchase_move_id.id), first)

    def test_cannot_cancel_after_posting(self):
        deal = self._deal(amount=300.0)
        deal.action_post()
        with self.assertRaises(UserError):
            deal.action_cancel()

    def _run(self, currency=None):
        run = self.env["pgt.consolidation.run"].create({
            "date_from": "2026-01-01",
            "date_to": "2026-12-31",
            "company_ids": [(6, 0, [self.seller.id, self.buyer.id])],
            "currency_id": (currency or self.seller.currency_id).id,
        })
        run.action_compute()
        return run

    def _stocked_product(self, qty=100.0):
        product = self.env["product.product"].create({
            "name": "调拨测试料号", "type": "consu", "is_storable": True, "tracking": "none",
        })
        from_wh = self.env["stock.warehouse"].search(
            [("company_id", "=", self.seller.id)], limit=1)
        self.env["stock.quant"]._update_available_quantity(
            product, from_wh.lot_stock_id, qty)
        return product, from_wh

    def test_picking_moves_stock_between_companies(self):
        """票和货必须一起动：过账后 WH 减少、离岸仓增加。"""
        product, from_wh = self._stocked_product(100.0)
        to_wh = self.env["stock.warehouse"].search(
            [("company_id", "=", self.buyer.id)], limit=1)
        deal = self._deal(amount=1000.0, qty=40.0, unit_cost=20.0,
                          from_warehouse_id=from_wh.id, to_warehouse_id=to_wh.id,
                          line_ids=[(0, 0, {"product_id": product.id, "qty": 40.0,
                                            "price_unit": 25.0})])
        deal.action_post()
        self.assertTrue(deal.picking_id and deal.picking_in_id, "应生成两段调拨")
        self.assertEqual(deal.picking_state, "done")
        self.assertEqual(deal.picking_in_state, "done")
        self.assertAlmostEqual(product.with_context(
            location=from_wh.lot_stock_id.id).qty_available, 60.0, places=2)
        self.assertAlmostEqual(product.with_company(self.buyer).with_context(
            location=to_wh.lot_stock_id.id).qty_available, 40.0, places=2)

    def test_picking_waits_when_stock_short(self):
        """库存不够时不硬发：留待处理调拨并写明原因，不能把库存发成负数。"""
        product, from_wh = self._stocked_product(10.0)
        to_wh = self.env["stock.warehouse"].search(
            [("company_id", "=", self.buyer.id)], limit=1)
        deal = self._deal(amount=500.0, qty=50.0, unit_cost=10.0,
                          from_warehouse_id=from_wh.id, to_warehouse_id=to_wh.id,
                          line_ids=[(0, 0, {"product_id": product.id, "qty": 50.0,
                                            "price_unit": 10.0})])
        deal.action_post()
        self.assertNotEqual(deal.picking_state, "done", "库存不足不得发完")
        self.assertTrue(deal.stock_note, "必须写明为什么没发出去")
        self.assertAlmostEqual(product.with_context(
            location=from_wh.lot_stock_id.id).qty_available, 10.0, places=2)

    def test_clerk_cannot_post_deal(self):
        """过账会同时产生两张凭证和两段调拨，越权执行等于替别人动两家主体的账。"""
        clerk = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "普通录入员", "login": "ic_clerk",
            "group_ids": [(6, 0, [self.env.ref("base.group_user").id])],
        })
        deal = self._deal(amount=100.0)
        with self.assertRaises(UserError):
            deal.with_user(clerk).action_post()
        self.assertEqual(deal.state, "draft", "被拦后不得留下半截状态")

    def test_no_picking_without_lines(self):
        deal = self._deal(amount=200.0)
        deal.action_post()
        self.assertFalse(deal.picking_id, "只出票的对开单不该凭空生成调拨")

    def test_unrealized_profit_only_on_remaining_stock(self):
        """未实现利润按「期末还在库的比例」算，不能全额剔也不能不剔。"""
        deal = self._deal(amount=1000.0, qty=100.0, unit_cost=8.0, remain_qty=40.0)
        # 内部利润 = 1000 - 100*8 = 200；留在库里的 40% 即 80
        self.assertAlmostEqual(deal.internal_profit, 200.0, places=2)
        self.assertAlmostEqual(deal.unrealized_profit, 80.0, places=2)

    def test_unrealized_is_zero_when_all_sold_out(self):
        deal = self._deal(amount=600.0, qty=60.0, unit_cost=5.0, remain_qty=0.0)
        self.assertAlmostEqual(deal.unrealized_profit, 0.0, places=2)

    def test_remain_qty_cannot_exceed_transfer(self):
        with self.assertRaises(UserError):
            self._deal(amount=100.0, qty=10.0, unit_cost=5.0, remain_qty=11.0)

    def test_consolidation_subtracts_unrealized_from_margin(self):
        before = self._run()
        deal = self._deal(amount=1000.0, qty=100.0, unit_cost=8.0, remain_qty=50.0)
        deal.action_post()
        after = self._run()
        self.assertAlmostEqual(
            after.unrealized_profit - before.unrealized_profit, 100.0, places=1,
            msg="留在库存里的 50% 内部利润必须从合并毛利中剔除")
        self.assertAlmostEqual(
            after.group_margin - before.group_margin, -100.0, places=1,
            msg="剔除后合并毛利应减少等额")

    def test_consolidation_counts_deals_without_cost(self):
        before = self._run()
        deal = self._deal(amount=500.0)
        deal.action_post()          # 没填 unit_cost
        after = self._run()
        self.assertEqual(after.deals_missing_cost - before.deals_missing_cost, 1,
                         "缺境内成本的单要计数，不能静默当 0")

    def test_consolidation_eliminates_internal_trade(self):
        # 库里已有真实单据，只能比「前后增量」，不能断言绝对值为 0
        before = self._run()
        deal = self._deal(amount=1000.0)
        deal.action_post()
        after = self._run()
        self.assertAlmostEqual(
            after.internal_amount - before.internal_amount, 1000.0, places=1)
        self.assertAlmostEqual(
            after.group_revenue - before.group_revenue, 0.0, places=1,
            msg="内部交易不得留在合并收入里")
        self.assertAlmostEqual(
            after.group_cost - before.group_cost, 0.0, places=1,
            msg="内部交易不得留在合并成本里")
        self.assertAlmostEqual(after.ar_ap_gap - before.ar_ap_gap, 0.0, places=1)
        # 采购侧必须也入到成本科目：只抵消收入不抵消成本会做出 100% 假毛利
        cost_before = sum(before.line_ids.mapped("internal_cost"))
        cost_after = sum(after.line_ids.mapped("internal_cost"))
        self.assertAlmostEqual(cost_after - cost_before, 1000.0, places=1,
                               msg="离岸主体的内部采购成本没有入账")

    def test_consolidation_keeps_external_sale(self):
        before = self._run(currency=self.buyer.currency_id)
        deal = self._deal(amount=400.0)
        deal.action_post()
        journal = self.env["account.journal"].with_company(self.buyer).search(
            [("type", "=", "sale"), ("company_id", "=", self.buyer.id)], limit=1)
        account = journal.default_account_id or self.env["account.account"].search([
            ("company_ids", "in", self.buyer.id), ("account_type", "=", "income")], limit=1)
        move = self.env["account.move"].with_company(self.buyer).create({
            "move_type": "out_invoice",
            "company_id": self.buyer.id,
            "journal_id": journal.id,
            "partner_id": self.partner.id,
            "invoice_date": "2026-06-20",
            "invoice_line_ids": [(0, 0, {
                "name": "对外销售", "quantity": 1, "price_unit": 250.0,
                "account_id": account.id,
            })],
        })
        move.action_post()
        after = self._run(currency=self.buyer.currency_id)
        self.assertAlmostEqual(
            after.group_revenue - before.group_revenue, 250.0, places=1,
            msg="对集团外的销售必须留在合并收入里")
