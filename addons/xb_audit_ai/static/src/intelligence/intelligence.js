/** @odoo-module **/

import { registry } from "@web/core/registry";
import { Component, onWillStart, useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

class XbAuditIntelligence extends Component {
    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ data: null, loading: true });
        onWillStart(async () => {
            this.state.data = await this.orm.call("xb.audit.rule", "get_dashboard_data", [], {
                period_days: 30,
            });
            this.state.loading = false;
        });
    }

    openChat() {
        this.action.doAction("xb_audit_ai.action_audit_ai_chat");
    }

    openDashboard() {
        this.action.doAction("xb_audit_trail.action_xb_audit_dashboard");
    }

    get kpis() {
        return this.state.data?.kpis || {};
    }
}

XbAuditIntelligence.template = "xb_audit_ai.Intelligence";

registry.category("actions").add("xb_audit_intelligence", XbAuditIntelligence);
