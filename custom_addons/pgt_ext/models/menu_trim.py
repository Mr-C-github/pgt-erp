from odoo import api, models


class PgtMenuTrim(models.AbstractModel):
    """一级应用裁剪。

    把没有业务入口价值的应用限给 base.group_system（管理员），而不是 active=False：
    管理员仍需进出，且随时可以放回。

    为什么放在 Python 方法里、由 data/ui_trim.xml 用 <function> 调用：
    pgt_ext 不依赖 mail / spreadsheet_dashboard / pgt_industry，全新库安装顺序不确定。
    在 XML 里直接 ref() 会在目标模块尚未安装时抛 "External ID not found" 并中断整批安装；
    而 <function eval="..."> 的求值上下文里没有 env，拿不到记录集。
    这里用 raise_if_not_found=False 取记录，取不到就跳过，重复升级安全。
    """

    _name = 'pgt.menu.trim'
    _description = '一级应用裁剪'

    # 口径表：只给管理员。业务平台用不到的入口，越少越省心。
    ADMIN_ONLY_MENUS = [
        'mail.menu_root_discuss',
        'spreadsheet_dashboard.spreadsheet_dashboard_menu_root',
        'pgt_industry.menu_pgt_industry_root',
    ]

    # 口径表：只给内部员工。这些应用本身不带组，等于对 portal（外部客户）也可见。
    # 2026-12-03 实测：销售 / 芯片贸易 / 费用 三个根菜单在 ir_ui_menu_group_rel 中无记录。
    # 数据层有 record rule 兜底，但菜单暴露本身不该发生 —— 尤其芯片贸易是自研的财务链路。
    INTERNAL_ONLY_MENUS = [
        'sale.sale_menu_root',
        'pgt_trade.menu_pgt_trade_root',
        'hr_expense.menu_hr_expense_root',
    ]

    @api.model
    def apply_menu_trim(self):
        admin = self.env.ref('base.group_system')
        internal = self.env.ref('base.group_user')
        for xmlid in self.ADMIN_ONLY_MENUS:
            menu = self.env.ref(xmlid, raise_if_not_found=False)
            if menu:
                menu.write({'group_ids': [(6, 0, admin.ids)]})
        for xmlid in self.INTERNAL_ONLY_MENUS:
            menu = self.env.ref(xmlid, raise_if_not_found=False)
            if menu:
                menu.write({'group_ids': [(6, 0, internal.ids)]})
        return True
