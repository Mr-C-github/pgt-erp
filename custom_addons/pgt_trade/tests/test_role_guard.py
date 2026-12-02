from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase


class TestRoleGuard(TransactionCase):
    """不可回退的财务动作必须拦住无关角色。

    这些动作此前只靠菜单隐藏：视图里看不到按钮，但 RPC 直接调方法就能执行。
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Users = cls.env['res.users'].with_context(no_reset_password=True)
        cls.clerk = Users.create({
            'name': '普通录入员', 'login': 'guard_clerk',
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id])],
        })
        cls.finance = Users.create({
            'name': '会计管理员', 'login': 'guard_finance',
            'group_ids': [(6, 0, [
                cls.env.ref('base.group_user').id,
                cls.env.ref('account.group_account_manager').id,
            ])],
        })

        partner = cls.env['res.partner'].create({'name': '守卫测试客户'})
        cls.declaration = cls.env['pgt.export.declaration'].create({
            'partner_id': partner.id, 'route': 'a_self', 'tolerance': 1.0,
            'line_ids': [(0, 0, {'product_name': '守卫测试', 'hs_code': '8542329900',
                                 'qty': 1, 'price_unit': 100})],
        })
        cls.refund = cls.env['pgt.tax.refund'].create({
            'declaration_id': cls.declaration.id, 'refund_amount': 13.0,
        })

    def test_clerk_cannot_confirm_refund(self):
        with self.assertRaises(UserError):
            self.refund.with_user(self.clerk).action_confirm()

    def test_clerk_cannot_mark_filed(self):
        with self.assertRaises(UserError):
            self.refund.with_user(self.clerk).action_mark_filed()

    def test_clerk_cannot_mark_received(self):
        with self.assertRaises(UserError):
            self.refund.with_user(self.clerk).action_mark_received()

    def test_finance_can_advance_refund(self):
        # refund_amount 由 HS 退税率算出，这里不构造计税条件，只验证角色放行
        self.refund.with_user(self.finance).action_mark_filed()
        self.assertEqual(self.refund.state, 'filed')

    def test_clerk_cannot_reconcile_agent_statement(self):
        statement = self.env['pgt.agent.statement'].create({
            'declaration_id': self.declaration.id,
            'received_amount': 100.0,
        })
        with self.assertRaises(UserError):
            statement.with_user(self.clerk).action_reconcile()

    def test_role_table_covers_every_guarded_action(self):
        """口径表本身要能被检查：写错 xmlid 会让守卫永远放行或永远拦住。"""
        guard = self.env['pgt.role.guard']
        for category, xids in guard.PGT_ROLES.items():
            for xid in xids:
                self.assertTrue(self.env.ref(xid, raise_if_not_found=False),
                                '%s 引用了不存在的组 %s' % (category, xid))
