/** @odoo-module **/

import { Component, onMounted, onWillUnmount, useEffect, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { browser } from "@web/core/browser/browser";
import { useHotkey } from "@web/core/hotkeys/hotkey_hook";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { useBus, useService } from "@web/core/utils/hooks";
import { useSortable } from "@web/core/utils/sortable_owl";
import { SIZES } from "@web/core/ui/ui_service";
import { computeAppsAndMenuItems } from "@web/webclient/menus/menu_helpers";
import {
    appHasNavigableEntry,
    appMatchesSearch,
    menuHitDepth,
    menuHitPrimaryLabel,
    menuHitPrimaryParts,
    menuHitSecondaryLabel,
    menuItemMatchesSearch,
    normalizeSearchText,
} from "./pgt_nav_utils";
import "./shell_sync";

const MENU_SEARCH_MAX = 20;

const LS_COLLAPSED = "pgt_nav_collapsed";
const LS_APP_ORDER = "pgt_nav_app_order";
const SWITCH_SLOW_MS = 8000;

function readStoredAppOrderIds() {
    try {
        const raw = browser.localStorage.getItem(LS_APP_ORDER);
        const parsed = raw ? JSON.parse(raw) : [];
        if (!Array.isArray(parsed)) {
            return [];
        }
        return parsed.map((id) => Number(id)).filter((id) => Number.isFinite(id));
    } catch {
        return [];
    }
}

function sortAppsByPriority(apps) {
    const rank = new Map(APP_PRIORITY_XMLIDS.map((x, i) => [x, i]));
    const sortKey = (app) => (rank.has(app.xmlid) ? rank.get(app.xmlid) : 1000);
    return [...apps].sort((a, b) => {
        const d = sortKey(a) - sortKey(b);
        if (d) {
            return d;
        }
        return (a.name || "").localeCompare(b.name || "", "zh-CN");
    });
}

function applyStoredAppOrder(defaultSortedApps, orderIds) {
    if (!orderIds.length) {
        return defaultSortedApps;
    }
    const byId = new Map(defaultSortedApps.map((app) => [app.id, app]));
    const ordered = [];
    const seen = new Set();
    for (const id of orderIds) {
        const app = byId.get(id);
        if (app) {
            ordered.push(app);
            seen.add(id);
        }
    }
    for (const app of defaultSortedApps) {
        if (!seen.has(app.id)) {
            ordered.push(app);
        }
    }
    return ordered;
}

const RAIL_HIDDEN_APP_XMLIDS = new Set(["base.menu_management"]);
const APP_MANAGER_XMLID = "base.menu_management";

/** 左轨应用顺序（全量根应用；未列出者按中文名排在后面） */
const APP_PRIORITY_XMLIDS = [
    "pgt_trade.menu_pgt_trade_root",
    "sale.sale_menu_root",
    "hr_expense.menu_hr_expense_root",
    "account.menu_finance",
    "stock.menu_stock_root",
    "purchase.menu_purchase_root",
    "pgt_industry.menu_pgt_industry_root",
    "contacts.menu_contacts",
    "mail.menu_root_discuss",
    "spreadsheet_dashboard.spreadsheet_dashboard_menu_root",
    "hr.menu_hr_root",
    "base.menu_administration",
];

export class PgtLeftNav extends Component {
    static template = "pgt_nav.LeftNav";
    static props = {};

    setup() {
        this.menuService = useService("menu");
        this.notification = useService("notification");
        this.ui = useState(useService("ui"));
        this.appListRef = useRef("appList");
        this.searchRef = useRef("searchInput");
        this.liveRef = useRef("live");
        this.slowTimer = null;
        this.sortSettleTimer = null;
        this.menuSearchItems = null;

        const stored = browser.localStorage.getItem(LS_COLLAPSED);
        this.state = useState({
            collapsed: stored === "1",
            activeAppId: this.menuService.getCurrentApp()?.id,
            switchingId: null,
            switchSlow: false,
            shellFullscreen: false,
            appFilter: "",
            liveMessage: "",
            appOrderIds: readStoredAppOrderIds(),
            appListDragging: false,
            sortSettlePulse: false,
        });

        useBus(this.env.bus, "MENUS:APP-CHANGED", () => {
            this.menuSearchItems = null;
            this.state.activeAppId = this.menuService.getCurrentApp()?.id;
            this.clearSwitchState();
        });
        useBus(this.env.bus, "ACTION_MANAGER:UI-UPDATED", ({ detail: mode }) => {
            this.state.shellFullscreen = mode === "fullscreen";
        });

        useEffect(
            () => {
                this.scrollActiveIntoView();
            },
            () => [this.state.activeAppId, this.state.collapsed, this.state.appFilter]
        );
        onMounted(() => this.scrollActiveIntoView());
        onWillUnmount(() => {
            this.clearSlowTimer();
            this.clearSortSettleTimer();
        });

        useHotkey(
            "h",
            () => {
                if (this.state.collapsed) {
                    this.state.collapsed = false;
                    browser.localStorage.setItem(LS_COLLAPSED, "0");
                }
                browser.requestAnimationFrame(() => this.focusActiveAppItem());
            },
            { global: true, isAvailable: () => this.isRailVisible() }
        );
        useHotkey("control+b", () => this.toggleCollapsed(), {
            global: true,
            isAvailable: () => this.isRailVisible(),
        });

        useSortable({
            ref: this.appListRef,
            elements: ".pgt_left_nav_app_draggable",
            handle: ".pgt_left_nav_drag_handle",
            enable: () => this.appSortEnabled,
            cursor: "grabbing",
            applyChangeOnDrop: true,
            placeholderClasses: ["pgt_left_nav_sort_placeholder"],
            followingElementClasses: ["pgt_left_nav_sort_following"],
            onDragStart: () => {
                this.clearSortSettleTimer();
                this.state.sortSettlePulse = false;
                this.state.appListDragging = true;
            },
            onDragEnd: () => {
                this.state.appListDragging = false;
                this.state.sortSettlePulse = true;
                this.sortSettleTimer = browser.setTimeout(() => {
                    this.state.sortSettlePulse = false;
                    this.sortSettleTimer = null;
                }, 380);
            },
            onDrop: (params) => this.onAppOrderDrop(params),
        });
    }

    get showRail() {
        return this.ui.size >= SIZES.LG && !this.state.shellFullscreen;
    }

    isRailVisible() {
        if (!this.showRail) {
            return false;
        }
        const rail = this.appListRef.el?.closest(".pgt_left_nav");
        return Boolean(rail && getComputedStyle(rail).display !== "none");
    }

    get appSortEnabled() {
        return !this.state.collapsed && !this.hasSearchQuery && !this.state.switchingId;
    }

    collectRailApps() {
        return this.menuService
            .getApps()
            .filter((app) => !app.xmlid || !RAIL_HIDDEN_APP_XMLIDS.has(app.xmlid))
            .filter((app) => appHasNavigableEntry(this.menuService, app));
    }

    get apps() {
        const defaultSorted = sortAppsByPriority(this.collectRailApps());
        return applyStoredAppOrder(defaultSorted, this.state.appOrderIds);
    }

    persistAppOrder(ids) {
        this.state.appOrderIds = ids;
        browser.localStorage.setItem(LS_APP_ORDER, JSON.stringify(ids));
    }

    onAppOrderDrop({ element, previous, next }) {
        const draggedId = Number(element.dataset.appId);
        if (!Number.isFinite(draggedId)) {
            return;
        }
        const currentIds = this.apps.map((app) => app.id);
        const from = currentIds.indexOf(draggedId);
        if (from < 0) {
            return;
        }
        let insertAt = 0;
        if (next) {
            insertAt = currentIds.indexOf(Number(next.dataset.appId));
        } else if (previous) {
            insertAt = currentIds.indexOf(Number(previous.dataset.appId)) + 1;
        }
        if (insertAt < 0) {
            insertAt = currentIds.length - 1;
        }
        const nextIds = currentIds.filter((id) => id !== draggedId);
        if (insertAt > from) {
            insertAt -= 1;
        }
        nextIds.splice(insertAt, 0, draggedId);
        this.persistAppOrder(nextIds);
        this.announce("已调整应用顺序");
    }

    get showAppManager() {
        return user.isSystem;
    }

    get showAppSearch() {
        return !this.state.collapsed;
    }

    get showSearchEmpty() {
        return (
            this.hasSearchQuery &&
            !this.filteredApps.length &&
            !this.filteredMenuHits.length
        );
    }

    get searchEnterTarget() {
        if (this.filteredApps.length) {
            return { kind: "app", app: this.filteredApps[0] };
        }
        const hit = this.filteredMenuHits[0];
        if (hit) {
            return { kind: "menu", hit };
        }
        return null;
    }

    get hasSearchQuery() {
        return Boolean(this.state.appFilter.trim());
    }

    getMenuSearchItems() {
        if (this.menuSearchItems) {
            return this.menuSearchItems;
        }
        const { menuItems } = computeAppsAndMenuItems(this.menuService.getMenuAsTree("root"));
        const hiddenAppIds = new Set();
        for (const app of this.menuService.getApps()) {
            if (app.xmlid && RAIL_HIDDEN_APP_XMLIDS.has(app.xmlid)) {
                hiddenAppIds.add(app.id);
            }
        }
        this.menuSearchItems = menuItems.filter((item) => !hiddenAppIds.has(item.appID));
        return this.menuSearchItems;
    }

    get filteredMenuHits() {
        const groups = this.filteredMenuHitGroups;
        const flat = [];
        for (const group of groups) {
            for (const hit of group.hits) {
                flat.push(hit);
            }
        }
        return flat;
    }

    get filteredMenuHitGroups() {
        const q = this.state.appFilter.trim();
        if (!q) {
            return [];
        }
        const hits = [];
        for (const item of this.getMenuSearchItems()) {
            const app = this.menuService.getMenu(item.appID);
            if (!app || (app.xmlid && RAIL_HIDDEN_APP_XMLIDS.has(app.xmlid))) {
                continue;
            }
            if (!menuItemMatchesSearch(item, q, app.name, app.xmlid)) {
                continue;
            }
            hits.push({ item, app });
        }
        const labelCounts = new Map();
        for (const hit of hits) {
            const key = normalizeSearchText(hit.item.label);
            labelCounts.set(key, (labelCounts.get(key) || 0) + 1);
        }
        const rank = new Map(APP_PRIORITY_XMLIDS.map((x, i) => [x, i]));
        const appRank = (app) => (rank.has(app.xmlid) ? rank.get(app.xmlid) : 1000);
        hits.sort((a, b) => {
            const ar = appRank(a.app) - appRank(b.app);
            if (ar) {
                return ar;
            }
            const dr =
                menuHitDepth(a.item, a.app) - menuHitDepth(b.item, b.app);
            if (dr) {
                return dr;
            }
            return (a.item.label || "").localeCompare(b.item.label || "", "zh-CN");
        });
        const capped = hits.slice(0, MENU_SEARCH_MAX);
        const groups = new Map();
        for (const hit of capped) {
            const ambiguous = (labelCounts.get(normalizeSearchText(hit.item.label)) || 0) > 1;
            const enriched = { ...hit, ambiguousLabel: ambiguous };
            if (!groups.has(hit.app.id)) {
                groups.set(hit.app.id, { app: hit.app, hits: [] });
            }
            groups.get(hit.app.id).hits.push(enriched);
        }
        return [...groups.values()].sort((a, b) => {
            const d = appRank(a.app) - appRank(b.app);
            if (d) {
                return d;
            }
            return (a.app.name || "").localeCompare(b.app.name || "", "zh-CN");
        });
    }

    get filteredApps() {
        const q = this.state.appFilter.trim();
        const base = this.apps;
        if (q) {
            return base.filter((app) => appMatchesSearch(app, q));
        }
        return base;
    }

    isActiveApp(app) {
        return this.state.activeAppId === app.id;
    }

    toggleCollapsed() {
        this.state.collapsed = !this.state.collapsed;
        browser.localStorage.setItem(LS_COLLAPSED, this.state.collapsed ? "1" : "0");
        if (!this.state.collapsed) {
            browser.requestAnimationFrame(() => this.searchRef.el?.focus?.());
        }
    }

    getInitial(app) {
        return (app.name || "?").trim().charAt(0);
    }

    firstActionMenu(node) {
        if (node.actionID) {
            return node;
        }
        for (const child of node.childrenTree || []) {
            const found = this.firstActionMenu(child);
            if (found) {
                return found;
            }
        }
        return null;
    }

    clearSlowTimer() {
        if (this.slowTimer) {
            browser.clearTimeout(this.slowTimer);
            this.slowTimer = null;
        }
    }

    clearSortSettleTimer() {
        if (this.sortSettleTimer) {
            browser.clearTimeout(this.sortSettleTimer);
            this.sortSettleTimer = null;
        }
    }

    clearSwitchState() {
        this.clearSlowTimer();
        this.state.switchingId = null;
        this.state.switchSlow = false;
        this.state.liveMessage = "";
    }

    announce(message) {
        this.state.liveMessage = message;
    }

    focusMainContent() {
        const main =
            document.querySelector(".o_action_manager .o_content") ||
            document.querySelector(".o_action_manager");
        if (main && !main.hasAttribute("tabindex")) {
            main.setAttribute("tabindex", "-1");
        }
        main?.focus?.({ preventScroll: true });
    }

    focusActiveAppItem() {
        const list = this.appListRef.el;
        if (!list) {
            return;
        }
        const el =
            list.querySelector(".pgt_left_nav_active:not(.pgt_left_nav_menu_hit)") ||
            list.querySelector(".pgt_left_nav_item:not(.pgt_left_nav_menu_hit):not(.pgt_left_nav_pending)") ||
            list.querySelector(".pgt_left_nav_menu_hit");
        el?.focus({ preventScroll: true });
    }

    navFocusableItems() {
        const list = this.appListRef.el;
        return list ? [...list.querySelectorAll(".pgt_left_nav_item")] : [];
    }

    scrollActiveIntoView() {
        const list = this.appListRef.el;
        if (!list) {
            return;
        }
        const active = list.querySelector(".pgt_left_nav_active");
        const reduceMotion = browser.matchMedia("(prefers-reduced-motion: reduce)").matches;
        active?.scrollIntoView({
            block: "nearest",
            behavior: reduceMotion ? "auto" : "smooth",
        });
    }

    menuHitPrimary(hit) {
        return menuHitPrimaryLabel(hit.item, hit.app, {
            ambiguousLabel: hit.ambiguousLabel,
        });
    }

    menuHitPrimaryLine(hit) {
        return menuHitPrimaryParts(hit.item, hit.app, {
            ambiguousLabel: hit.ambiguousLabel,
        });
    }

    menuHitSecondary(hit) {
        return menuHitSecondaryLabel(hit.item, hit.app, {
            ambiguousLabel: hit.ambiguousLabel,
        });
    }

    menuHitDepthLevel(hit) {
        const depth = menuHitDepth(hit.item, hit.app);
        return Math.min(Math.max(depth, 1), 4);
    }

    async onMenuHitClick(hit) {
        if (this.state.switchingId) {
            return;
        }
        const label = hit.item.label || "";
        this.state.switchingId = hit.item.id;
        this.state.switchSlow = false;
        this.announce(`正在打开「${label}」…`);
        this.clearSlowTimer();
        this.slowTimer = browser.setTimeout(() => {
            if (this.state.switchingId === hit.item.id) {
                this.state.switchSlow = true;
                this.announce(`仍在加载「${label}」，请稍候…`);
            }
        }, SWITCH_SLOW_MS);
        try {
            await this.menuService.selectMenu(hit.item);
            this.state.appFilter = "";
            this.announce(`已打开「${label}」`);
            browser.requestAnimationFrame(() => this.focusMainContent());
        } catch {
            this.notification.add(_t("无法打开「%s」", label), { type: "danger" });
            this.announce("打开失败");
        } finally {
            if (this.state.switchingId === hit.item.id) {
                this.clearSwitchState();
            }
        }
    }

    onMenuHitKeydown(hit, ev) {
        if (ev.key === "Enter" || ev.key === " ") {
            ev.preventDefault();
            this.onMenuHitClick(hit);
        }
    }

    async onAppClick(app) {
        if (this.state.switchingId && this.state.switchingId !== app.id) {
            return;
        }
        if (this.isActiveApp(app)) {
            this.announce(`当前已在「${app.name}」`);
            return;
        }
        const target = app.actionID
            ? app
            : this.firstActionMenu(this.menuService.getMenuAsTree(app.id));
        if (!target) {
            this.notification.add(_t("该应用下没有可打开的菜单"), { type: "warning" });
            return;
        }
        this.state.switchingId = app.id;
        this.state.switchSlow = false;
        this.announce(`正在打开「${app.name}」…`);
        this.clearSlowTimer();
        this.slowTimer = browser.setTimeout(() => {
            if (this.state.switchingId === app.id) {
                this.state.switchSlow = true;
                this.announce(`仍在加载「${app.name}」，请稍候…`);
            }
        }, SWITCH_SLOW_MS);
        try {
            await this.menuService.selectMenu(target);
            this.announce(`已打开「${app.name}」`);
            browser.requestAnimationFrame(() => this.focusMainContent());
        } catch {
            this.notification.add(_t("无法打开「%s」", app.name), { type: "danger" });
            this.announce("打开失败");
        } finally {
            if (this.state.switchingId === app.id) {
                this.clearSwitchState();
            }
        }
    }

    async onOpenAppManager(ev) {
        ev.preventDefault();
        const menu = this.menuService
            .getAll()
            .find((m) => m.xmlid === APP_MANAGER_XMLID);
        if (!this.showAppManager) {
            this.notification.add(_t("仅系统管理员可管理应用"), { type: "warning" });
            return;
        }
        if (menu) {
            await this.menuService.selectMenu(menu);
        } else {
            this.notification.add(_t("找不到应用管理菜单"), { type: "danger" });
        }
    }

    onAppKeydown(app, ev) {
        if (ev.key === "Enter" || ev.key === " ") {
            ev.preventDefault();
            this.onAppClick(app);
        }
    }

    onListKeydown(ev) {
        if (ev.target === this.searchRef.el) {
            if (ev.key === "ArrowDown") {
                ev.preventDefault();
                this.focusActiveAppItem();
            }
            return;
        }
        const list = this.appListRef.el;
        if (!list) {
            return;
        }
        const items = this.navFocusableItems();
        const index = items.indexOf(ev.target);
        if (index < 0) {
            return;
        }
        let next = index;
        if (ev.key === "ArrowDown") {
            next = Math.min(index + 1, items.length - 1);
        } else if (ev.key === "ArrowUp") {
            next = Math.max(index - 1, 0);
        } else if (ev.key === "Home") {
            next = 0;
        } else if (ev.key === "End") {
            next = items.length - 1;
        } else {
            return;
        }
        ev.preventDefault();
        items[next]?.focus({ preventScroll: true });
    }

    onSearchKeydown(ev) {
        if (ev.key === "Escape") {
            this.state.appFilter = "";
            ev.stopPropagation();
            return;
        }
        if (ev.key === "Enter") {
            const target = this.searchEnterTarget;
            if (!target) {
                return;
            }
            ev.preventDefault();
            if (target.kind === "app") {
                this.onAppClick(target.app);
            } else {
                this.onMenuHitClick(target.hit);
            }
        }
    }
}

registry.category("main_components").add("pgt_nav.LeftNav", {
    Component: PgtLeftNav,
});