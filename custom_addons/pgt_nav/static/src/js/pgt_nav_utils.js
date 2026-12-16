/** @odoo-module **/

import { router } from "@web/core/browser/router";

export const SECTION_ACTIVE_CLASS = "pgt_section_active";
export const MENU_CURRENT_CLASS = "pgt_menu_current";

/**
 * client / 路由兜底：tag 或 path → 顶栏分段菜单 xmlid（仅壳层高亮）。
 * S0 应用列表与 pgt_ext `pgt.menu.trim` 协动：getApps() 已按菜单组过滤；无子菜单应用由 appHasNavigableEntry 剔除。
 */
export const ACTION_SECTION_MENU_XMLIDS = {
    discuss: "mail.menu_root_discuss",
    mail: "mail.menu_root_discuss",
    "mail.action_discuss": "mail.menu_root_discuss",
};

function actionMatchKeys(action) {
    const keys = new Set();
    if (!action) {
        return keys;
    }
    if (action.id) {
        keys.add(String(action.id));
        keys.add(`action-${action.id}`);
    }
    const path = action.path || action.tag;
    if (path) {
        keys.add(path);
        const short = path.includes(".") ? path.split(".").pop() : path;
        if (short) {
            keys.add(short);
        }
    }
    if (action.tag) {
        keys.add(action.tag);
        const short = action.tag.includes(".") ? action.tag.split(".").pop() : action.tag;
        if (short) {
            keys.add(short);
        }
    }
    if (action.xml_id) {
        keys.add(action.xml_id);
    }
    const stack = router.current?.actionStack;
    const top = stack?.at(-1);
    if (top?.action !== undefined && top?.action !== null) {
        keys.add(String(top.action));
    }
    const raw = router.current?.action;
    if (raw !== undefined && raw !== null) {
        keys.add(String(raw));
    }
    return keys;
}

export function menuMatchesAction(node, action) {
    if (!node || !action) {
        return false;
    }
    const keys = actionMatchKeys(action);
    if (node.actionID && keys.has(String(node.actionID))) {
        return true;
    }
    if (node.actionPath && keys.has(node.actionPath)) {
        return true;
    }
    if (node.xmlid && keys.has(node.xmlid)) {
        return true;
    }
    return false;
}

export function menuTreeContainsAction(node, action) {
    if (!node) {
        return false;
    }
    if (menuMatchesAction(node, action)) {
        return true;
    }
    return (node.childrenTree || []).some((child) => menuTreeContainsAction(child, action));
}

function resolveSectionIdByHint(menuService, appId, action) {
    if (!appId || !action) {
        return null;
    }
    const keys = actionMatchKeys(action);
    for (const key of keys) {
        const hintXmlid = ACTION_SECTION_MENU_XMLIDS[key];
        if (!hintXmlid) {
            continue;
        }
        const tree = menuService.getMenuAsTree(appId);
        for (const section of tree.childrenTree || []) {
            if (section.xmlid === hintXmlid || menuTreeContainsAction(section, action)) {
                return section.id;
            }
        }
    }
    return null;
}

export function findActiveSectionId(menuService, appId, action) {
    if (!appId || !action) {
        return null;
    }
    const tree = menuService.getMenuAsTree(appId);
    for (const section of tree.childrenTree || []) {
        if (menuTreeContainsAction(section, action)) {
            return section.id;
        }
    }
    return resolveSectionIdByHint(menuService, appId, action);
}

export function findCurrentMenuId(menuService, appId, action) {
    if (!appId || !action) {
        return null;
    }
    const tree = menuService.getMenuAsTree(appId);
    let found = null;
    let foundDepth = -1;
    const walk = (node, depth) => {
        if (menuMatchesAction(node, action) && depth >= foundDepth) {
            found = node.id;
            foundDepth = depth;
        }
        for (const child of node.childrenTree || []) {
            walk(child, depth + 1);
        }
    };
    for (const section of tree.childrenTree || []) {
        walk(section, 0);
    }
    return found;
}

export function getMenuNode(menuService, menuId) {
    if (!menuId) {
        return null;
    }
    const menu = menuService.getMenu(menuId);
    return menu || null;
}

export function getSectionName(menuService, appId, sectionId) {
    if (!sectionId || !appId) {
        return "";
    }
    const tree = menuService.getMenuAsTree(appId);
    const section = (tree.childrenTree || []).find((s) => s.id === sectionId);
    return section?.name?.trim() || "";
}

/** 可打开的叶子菜单数量（有 action 且无子层） */
export function menuTreeLeafCount(node) {
    if (!node) {
        return 0;
    }
    if (!node.childrenTree?.length) {
        return node.actionID ? 1 : 0;
    }
    let n = 0;
    for (const child of node.childrenTree) {
        n += menuTreeLeafCount(child);
    }
    return n;
}

/** 若分段下仅一条可打开菜单，返回该叶子；否则 null（保留下拉） */
export function soleMenuLeaf(section) {
    if (!section || menuTreeLeafCount(section) !== 1) {
        return null;
    }
    const walk = (node) => {
        if (!node.childrenTree?.length) {
            return node.actionID ? node : null;
        }
        for (const child of node.childrenTree) {
            const hit = walk(child);
            if (hit) {
                return hit;
            }
        }
        return null;
    };
    return walk(section);
}

/**
 * S0 筛选别名：键为应用根菜单 xmlid，值为额外可搜关键词（口语 / 缩写）。
 * 匹配前会经 normalizeSearchText 归一化。
 */
export const APP_SEARCH_ALIASES = {
    "pgt_trade.menu_pgt_trade_root": ["报关", "退税", "芯片", "贸易", "出口", "代理", "综服"],
    "hr_expense.menu_hr_expense_root": ["报销", "费用", "报关费", "支出"],
    "sale.sale_menu_root": ["销售", "订单", "SO"],
    "purchase.menu_purchase_root": ["采购", "进货", "PO"],
    "stock.menu_stock_root": ["库存", "仓储", "仓库"],
    "account.menu_finance": ["财务", "会计", "发票", "应收", "应付"],
    "contacts.menu_contacts": ["联系人", "客户", "地址簿"],
    "mail.menu_root_discuss": ["讨论", "消息", "聊天", "邮件", "频道"],
};

/** 筛选关键词：小写、NFKC、去空白 */
export function normalizeSearchText(text) {
    if (text === undefined || text === null) {
        return "";
    }
    return String(text).trim().toLowerCase().normalize("NFKC").replace(/\s+/g, "");
}

export function appSearchHaystack(app) {
    const parts = [app?.name || ""];
    const aliases = app?.xmlid ? APP_SEARCH_ALIASES[app.xmlid] : undefined;
    if (aliases?.length) {
        parts.push(...aliases);
    }
    return normalizeSearchText(parts.join("\n"));
}

export function appMatchesSearch(app, rawQuery) {
    const q = normalizeSearchText(rawQuery);
    if (!q) {
        return true;
    }
    return appSearchHaystack(app).includes(q);
}

/** 可导航子菜单（非根应用）匹配：菜单名 + 面包屑 + 所属应用名 + 应用别名 */
export function menuItemSearchHaystack(menuItem, appName, appXmlid) {
    const parts = [menuItem?.label || "", menuItem?.parents || "", appName || ""];
    const aliases = appXmlid ? APP_SEARCH_ALIASES[appXmlid] : undefined;
    if (aliases?.length) {
        parts.push(...aliases);
    }
    return normalizeSearchText(parts.join("\n"));
}

export function menuItemMatchesSearch(menuItem, rawQuery, appName, appXmlid) {
    const q = normalizeSearchText(rawQuery);
    if (!q) {
        return false;
    }
    return menuItemSearchHaystack(menuItem, appName, appXmlid).includes(q);
}

/** 「销售 / 配置」→ ["销售","配置"]；去掉与根应用重名的尾段 */
export function menuHitPathSegments(parents, appName) {
    const app = (appName || "").trim();
    const segments = String(parents || "")
        .split("/")
        .map((s) => s.trim())
        .filter(Boolean);
    if (segments.length && app && segments[segments.length - 1] === app) {
        segments.pop();
    }
    return segments;
}

/** 去掉首尾应用名、连续重复段，以及与当前菜单同名的末段 */
export function menuHitContextTrail(menuItem, app) {
    const appName = (app?.name || "").trim();
    const label = (menuItem?.label || "").trim();
    let segments = menuHitPathSegments(menuItem?.parents, appName);
    while (segments.length && appName && segments[0] === appName) {
        segments.shift();
    }
    const deduped = [];
    for (const seg of segments) {
        if (deduped[deduped.length - 1] !== seg) {
            deduped.push(seg);
        }
    }
    if (deduped.length && label && deduped[deduped.length - 1] === label) {
        deduped.pop();
    }
    return deduped;
}

export function menuHitDepth(menuItem, app) {
    return menuHitContextTrail(menuItem, app).length;
}

/**
 * 功能搜索主行：可选父段（灰）+ 标题；重名或较深时展示「父 › 子」。
 * @returns {{ crumb: string, title: string, compound: string }}
 */
export function menuHitPrimaryParts(menuItem, app, { ambiguousLabel = false } = {}) {
    const label = (menuItem?.label || "").trim() || "—";
    const trail = menuHitContextTrail(menuItem, app);
    const needsParent =
        ambiguousLabel || trail.length >= 2 || (trail.length === 1 && trail[0] !== label);
    let crumb = "";
    if (needsParent && trail.length) {
        crumb = trail[trail.length - 1];
        if (crumb === label && trail.length > 1) {
            crumb = trail[trail.length - 2];
        }
    }
    if (crumb && crumb !== label) {
        return { crumb, title: label, compound: `${crumb} › ${label}` };
    }
    return { crumb: "", title: label, compound: label };
}

export function menuHitPrimaryLabel(menuItem, app, options = {}) {
    return menuHitPrimaryParts(menuItem, app, options).compound;
}

/** 副标题：仅展示主行未出现的上级路径（应用名已在分组标题中） */
export function menuHitSecondaryLabel(menuItem, app, { ambiguousLabel = false } = {}) {
    const trail = menuHitContextTrail(menuItem, app);
    if (trail.length <= 1) {
        return "";
    }
    const parts = menuHitPrimaryParts(menuItem, app, { ambiguousLabel });
    const prefix = trail.slice(0, -1);
    if (!prefix.length) {
        return "";
    }
    return prefix.join(" › ");
}

export function appHasNavigableEntry(menuService, app) {
    if (!app) {
        return false;
    }
    if (app.actionID) {
        return true;
    }
    const tree = menuService.getMenuAsTree(app.id);
    const walk = (node) => {
        if (node.actionID) {
            return true;
        }
        return (node.childrenTree || []).some(walk);
    };
    return (tree.childrenTree || []).some(walk);
}