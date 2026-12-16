/** @odoo-module **/

import { Component, onMounted, onWillUnmount, useEffect, useState, xml } from "@odoo/owl";
import { browser } from "@web/core/browser/browser";
import { routerBus } from "@web/core/browser/router";
import { registry } from "@web/core/registry";
import { SIZES } from "@web/core/ui/ui_service";
import { useBus, useService } from "@web/core/utils/hooks";
import {
    findActiveSectionId,
    findCurrentMenuId,
    getMenuNode,
    getSectionName,
    MENU_CURRENT_CLASS,
    SECTION_ACTIVE_CLASS,
} from "./pgt_nav_utils";

const CP_DEDUP_TITLE = "pgt_cp_dedup_title";
const CP_DEDUP_TRAIL = "pgt_cp_dedup_trail";
const MORE_ACTIVE_CLASS = "pgt_section_in_more";

function clearSectionHighlights(root) {
    root?.querySelectorAll(`.${SECTION_ACTIVE_CLASS}`).forEach((el) => el.classList.remove(SECTION_ACTIVE_CLASS));
    document.querySelectorAll(".o_menu_sections_more button").forEach((btn) => {
        btn.classList.remove(MORE_ACTIVE_CLASS);
        btn.removeAttribute("data-tooltip");
        btn.removeAttribute("aria-label");
    });
}

function applySectionHighlight(menuService, actionService) {
    const root = document.querySelector(".o_web_client:has(.pgt_left_nav) .o_menu_sections");
    if (!root) {
        return null;
    }
    clearSectionHighlights(root);
    const app = menuService.getCurrentApp();
    const action = actionService.currentController?.action;
    const sectionId = findActiveSectionId(menuService, app?.id, action);
    if (!sectionId) {
        return null;
    }
    let marker = root.querySelector(`[data-section="${sectionId}"]`);
    let target =
        marker?.closest("button.o-dropdown.dropdown-toggle") ||
        marker?.closest(".o-dropdown-item.o_nav_entry") ||
        marker?.closest(".o_nav_entry");
    if (!target) {
        const more = root.querySelector(".o_menu_sections_more button");
        if (more) {
            more.classList.add(MORE_ACTIVE_CLASS);
            const sectionName = getSectionName(menuService, app?.id, sectionId);
            if (sectionName) {
                const tip = `更多菜单（当前分段：${sectionName}）`;
                more.setAttribute("data-tooltip", tip);
                more.setAttribute("aria-label", tip);
            }
        }
    } else {
        target.classList.add(SECTION_ACTIVE_CLASS);
    }
    return { appId: app.id, sectionId };
}

function matchDropdownMenuItem(root, menuId, xmlid) {
    return (
        root.querySelector(`.dropdown-item[data-section="${menuId}"]`) ||
        (xmlid && root.querySelector(`.dropdown-item[data-menu-xmlid="${xmlid}"]`))
    );
}

function matchFlatSectionEntry(root, menuId, xmlid) {
    return (
        (xmlid && root.querySelector(`.o_menu_sections .o_nav_entry[data-menu-xmlid="${xmlid}"]`)) ||
        root.querySelector(`.o_menu_sections .o_nav_entry[data-section="${menuId}"]`)
    );
}

function findMenuCurrentElement(menuService, menuId) {
    const node = getMenuNode(menuService, menuId);
    if (!node) {
        return null;
    }
    for (const menu of document.querySelectorAll(".o-dropdown--menu.dropdown-menu.show")) {
        const hit = matchDropdownMenuItem(menu, menuId, node.xmlid);
        if (hit) {
            return hit;
        }
    }
    return (
        matchDropdownMenuItem(document, menuId, node.xmlid) ||
        matchFlatSectionEntry(document, menuId, node.xmlid)
    );
}

function applyDropdownMenuCurrent(menuService, actionService) {
    document
        .querySelectorAll(`.o-dropdown--menu .dropdown-item.${MENU_CURRENT_CLASS}`)
        .forEach((el) => el.classList.remove(MENU_CURRENT_CLASS));
    document
        .querySelectorAll(`.o_menu_sections .o_nav_entry.${MENU_CURRENT_CLASS}`)
        .forEach((el) => el.classList.remove(MENU_CURRENT_CLASS));

    const app = menuService.getCurrentApp();
    const action = actionService.currentController?.action;
    const menuId = findCurrentMenuId(menuService, app?.id, action);
    if (!menuId) {
        return;
    }
    findMenuCurrentElement(menuService, menuId)?.classList.add(MENU_CURRENT_CLASS);
}

function applyControlPanelDedup(menuService, actionService) {
    const panel = document.querySelector(".o_control_panel");
    if (!panel || !document.querySelector(".pgt_left_nav")) {
        panel?.classList.remove(CP_DEDUP_TITLE, CP_DEDUP_TRAIL);
        return;
    }
    const app = menuService.getCurrentApp();
    const action = actionService.currentController?.action;
    const sectionId = findActiveSectionId(menuService, app?.id, action);
    const sectionName = getSectionName(menuService, app?.id, sectionId);
    const lastTitle = panel.querySelector(".o_last_breadcrumb_item.active span.min-w-0");
    const text = lastTitle?.textContent?.trim();
    const trailAnchors = panel.querySelectorAll("ol.breadcrumb .breadcrumb-item a");
    const hasTrail = trailAnchors.length > 0;

    panel.classList.remove(CP_DEDUP_TITLE, CP_DEDUP_TRAIL);
    if (!sectionName) {
        return;
    }
    if (!hasTrail && text === sectionName) {
        panel.classList.add(CP_DEDUP_TITLE);
        return;
    }
    const lastTrail = trailAnchors[trailAnchors.length - 1]?.textContent?.trim();
    if (hasTrail && lastTrail === sectionName && text === sectionName) {
        panel.classList.add(CP_DEDUP_TRAIL);
    }
}

function shellSync(menuService, actionService, ui) {
    if (ui.size < SIZES.LG || !document.querySelector(".pgt_left_nav")) {
        clearSectionHighlights(document.querySelector(".o_menu_sections"));
        document.querySelector(".o_control_panel")?.classList.remove(CP_DEDUP_TITLE, CP_DEDUP_TRAIL);
        document
            .querySelectorAll(`.dropdown-item.${MENU_CURRENT_CLASS}`)
            .forEach((el) => el.classList.remove(MENU_CURRENT_CLASS));
        return;
    }
    applySectionHighlight(menuService, actionService);
    applyDropdownMenuCurrent(menuService, actionService);
    applyControlPanelDedup(menuService, actionService);
}

function scheduleShellSync(menuService, actionService, ui) {
    browser.requestAnimationFrame(() => {
        browser.requestAnimationFrame(() => {
            shellSync(menuService, actionService, ui);
        });
    });
}

export class PgtShellSync extends Component {
    static template = xml`<t/>`;
    static props = {};

    setup() {
        this.menuService = useService("menu");
        this.actionService = useService("action");
        this.ui = useState(useService("ui"));
        this._menuObserver = null;

        const sync = () => scheduleShellSync(this.menuService, this.actionService, this.ui);

        useBus(this.env.bus, "MENUS:APP-CHANGED", sync);
        useBus(this.env.bus, "ACTION_MANAGER:UI-UPDATED", sync);
        useBus(this.env.bus, "ACTION_MANAGER:UPDATE", sync);
        useBus(routerBus, "ROUTE_CHANGE", sync);
        useBus(this.env.bus, "WEB_CLIENT_READY", sync);
        useBus(this.env.bus, "PGT_NAV:SHELL_SYNC", sync);

        onMounted(() => {
            sync();
            const sections = document.querySelector(".o_menu_sections");
            if (sections && typeof MutationObserver !== "undefined") {
                this._menuObserver = new MutationObserver(sync);
                this._menuObserver.observe(sections, { childList: true, subtree: true, attributes: true });
            }
        });
        onWillUnmount(() => {
            this._menuObserver?.disconnect();
        });
        useEffect(sync, () => [this.ui.size, this.actionService.currentController?.action?.id]);
    }
}

registry.category("main_components").add("pgt_nav.ShellSync", {
    Component: PgtShellSync,
});