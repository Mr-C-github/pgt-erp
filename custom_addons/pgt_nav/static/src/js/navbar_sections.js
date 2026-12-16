/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { NavBar } from "@web/webclient/navbar/navbar";
import { soleMenuLeaf } from "./pgt_nav_utils";

/**
 * 行业标准：分段下仅一条可打开菜单时，顶栏直接跳转，不展开「一行下级菜单」。
 * 标签仍用分段名（如「配置」），动作走唯一叶子（如「仪表板」）。
 */
patch(NavBar.prototype, {
    pgtSectionUseDirectLink(section) {
        if (!section?.childrenTree?.length) {
            return true;
        }
        return Boolean(soleMenuLeaf(section));
    },

    pgtSectionShowsDropdown(section) {
        return Boolean(section?.childrenTree?.length) && !soleMenuLeaf(section);
    },

    pgtSectionNavTarget(section) {
        return soleMenuLeaf(section) || section;
    },
});