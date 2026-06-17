/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { FormController } from "@web/views/form/form_controller";

const SKIP_MODELS = new Set([
    "xb.audit.rule",
    "xb.audit.log",
    "xb.audit.log.line",
    "xb.audit.retention",
    "xb.audit.outbox",
    "xb.audit.http.session",
    "xb.audit.http.request",
]);

export class XbAuditTimelinePanel extends Component {
    static template = "xb_audit_trail.RecordTimeline";
    static props = {
        model: String,
        resId: Number,
    };

    setup() {
        this.orm = useService("orm");
        this.state = useState({ data: null, loading: true, tracked: false });
        onWillStart(async () => {
            if (!this.props.resId || SKIP_MODELS.has(this.props.model)) {
                this.state.loading = false;
                return;
            }
            const tracked = await this.orm.call("xb.audit.rule", "is_model_tracked", [this.props.model]);
            this.state.tracked = tracked;
            if (!tracked) {
                this.state.loading = false;
                return;
            }
            this.state.data = await this.orm.call(
                "xb.audit.rule",
                "get_timeline",
                [this.props.model, this.props.resId],
                { limit: 30 }
            );
            this.state.loading = false;
        });
    }
}

FormController.components = {
    ...FormController.components,
    XbAuditTimelinePanel,
};
