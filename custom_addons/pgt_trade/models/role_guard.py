from odoo import _, models
from odoo.exceptions import UserError


class PgtRoleGuard(models.AbstractModel):
    """统一角色口径：不可回退的动作到底谁能按。

    为什么集中在这里：此前只有「报关单复核」在 Python 层校验群组，其余动作
    （确认退税、综服对账、资产关账、内部对开过账、合并测算）都只靠菜单隐藏，
    RPC 一发就绕过。口径分散在各模型里，迟早出现两处不一致。

    口径表（改这里等于改全系统）：

        finance        会计管理员 / 财务复核员 —— 动账、锁账期、确认应收应付
        approver       财务复核员 —— 单据复核
        stock          仓库管理员 —— 只动库存不动账
        stock_or_finance 二者任一 —— 内部调拨重试（既可能是仓库补货，也可能是财务改单）
        consolidation  会计管理员 —— 编合并表

    应急通道：系统管理员一律放行。复核员不在岗时整条链路不该停摆，
    且被操作的单据都记 approved_by / audit.log，事后查得到是谁按的。
    """

    _name = 'pgt.role.guard'
    _description = '角色守卫'

    PGT_ROLES = {
        'finance': ('account.group_account_manager', 'pgt_trade.group_approver'),
        'approver': ('pgt_trade.group_approver',),
        'stock': ('stock.group_stock_manager',),
        'stock_or_finance': ('stock.group_stock_manager', 'account.group_account_manager'),
        'consolidation': ('account.group_account_manager',),
    }

    def _pgt_require(self, category, label):
        """不满足角色时抛 UserError；满足则静默返回。"""
        if self.env.user.has_group('base.group_system') or self.env.su:
            return True
        xids = self.PGT_ROLES[category]
        for xid in xids:
            if self.env.ref(xid, raise_if_not_found=False) and self.env.user.has_group(xid):
                return True
        names = []
        for xid in xids:
            group = self.env.ref(xid, raise_if_not_found=False)
            if group:
                names.append(group.full_name or group.name)
        raise UserError(_('「%(action)s」仅限 %(roles)s 执行；当前账号没有对应角色，'
                          '请联系管理员授权。')
                        % {'action': label, 'roles': '、'.join(names) or '财务负责人'})
