/** @odoo-module **/

import { browser } from "@web/core/browser/browser";
import { patch } from "@web/core/utils/patch";
import { Dropdown } from "@web/core/dropdown/dropdown";

const LG_MEDIA = "(min-width: 992px)";
const HOVER_DISMISS_MS = 200;

/** @type {WeakMap<Dropdown, () => void>} */
const hoverDismissDisposers = new WeakMap();

function isPgtSectionTopDropdown(component) {
    if (component.props.manual || component.hasParent) {
        return false;
    }
    let target;
    try {
        target = component.target;
    } catch {
        return false;
    }
    if (!target?.closest) {
        return false;
    }
    if (!document.querySelector(".pgt_left_nav")) {
        return false;
    }
    if (!window.matchMedia(LG_MEDIA).matches) {
        return false;
    }
    return Boolean(target.closest(".o_menu_sections"));
}

function clearDismissTimer(dropdown) {
    if (dropdown._pgtDismissTimer) {
        browser.clearTimeout(dropdown._pgtDismissTimer);
        dropdown._pgtDismissTimer = null;
    }
}

function disposeSectionHoverDismiss(dropdown) {
    clearDismissTimer(dropdown);
    hoverDismissDisposers.get(dropdown)?.();
    hoverDismissDisposers.delete(dropdown);
}

function setupSectionHoverDismiss(dropdown) {
    disposeSectionHoverDismiss(dropdown);
    const target = dropdown.target;
    const armClose = () => {
        clearDismissTimer(dropdown);
        dropdown._pgtDismissTimer = browser.setTimeout(() => {
            if (dropdown.state.isOpen) {
                dropdown.state.close();
            }
        }, HOVER_DISMISS_MS);
    };
    const cancelClose = () => clearDismissTimer(dropdown);

    const onLeaveTarget = (ev) => {
        const menu = dropdown.menuRef?.el;
        const next = ev.relatedTarget;
        if (menu && next instanceof Node && menu.contains(next)) {
            return;
        }
        armClose();
    };

    const onLeaveMenu = (ev) => {
        const next = ev.relatedTarget;
        if (next instanceof Node && target.contains(next)) {
            return;
        }
        armClose();
    };

    const bindMenu = () => {
        const menu = dropdown.menuRef?.el;
        if (!menu || menu.dataset.pgtHoverDismiss === "1") {
            return Boolean(menu);
        }
        menu.dataset.pgtHoverDismiss = "1";
        menu.addEventListener("mouseenter", cancelClose);
        menu.addEventListener("mouseleave", onLeaveMenu);
        return true;
    };

    target.addEventListener("mouseenter", cancelClose);
    target.addEventListener("mouseleave", onLeaveTarget);

    let raf = null;
    const tryBindMenu = () => {
        if (bindMenu() || !dropdown.state.isOpen) {
            return;
        }
        raf = browser.requestAnimationFrame(tryBindMenu);
    };
    tryBindMenu();

    hoverDismissDisposers.set(dropdown, () => {
        cancelClose();
        target.removeEventListener("mouseenter", cancelClose);
        target.removeEventListener("mouseleave", onLeaveTarget);
        if (raf) {
            browser.cancelAnimationFrame(raf);
        }
        const menu = dropdown.menuRef?.el;
        if (menu) {
            menu.removeEventListener("mouseenter", cancelClose);
            menu.removeEventListener("mouseleave", onLeaveMenu);
            delete menu.dataset.pgtHoverDismiss;
        }
    });
}

patch(Dropdown.prototype, {
    handleMouseEnter() {
        if (this.props.disabled) {
            return;
        }
        if (isPgtSectionTopDropdown(this)) {
            this.state.open();
            return;
        }
        if (this.hasParent || this.group.isOpen) {
            this.target.focus();
            this.state.open();
        }
    },

    handleClick(event) {
        if (isPgtSectionTopDropdown(this)) {
            if (this.props.disabled) {
                return;
            }
            event.stopPropagation();
            if (this.state.isOpen) {
                this.state.close();
            } else {
                this.state.open();
            }
            return;
        }
        if (this.props.disabled) {
            return;
        }
        event.stopPropagation();
        if (this.state.isOpen && !this.hasParent) {
            this.state.close();
        } else {
            this.state.open();
        }
    },

    onOpened() {
        super.onOpened(...arguments);
        if (isPgtSectionTopDropdown(this)) {
            setupSectionHoverDismiss(this);
            browser.requestAnimationFrame(() => {
                this.env.bus.trigger("PGT_NAV:SHELL_SYNC");
            });
        }
    },

    onClosed() {
        disposeSectionHoverDismiss(this);
        super.onClosed(...arguments);
    },
});