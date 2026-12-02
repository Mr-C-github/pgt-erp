import { Dialog } from "@web/core/dialog/dialog";

import { Component } from "@odoo/owl";

export class UpgradeDialog extends Component {
    static template = "web.UpgradeDialog";
    static components = { Dialog };
    static props = {
        close: Function,
    };
    _confirmUpgrade() {
        this.props.close();
    }
}
