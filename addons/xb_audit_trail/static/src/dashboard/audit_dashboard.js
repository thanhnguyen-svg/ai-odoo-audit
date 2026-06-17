/** @odoo-module **/

import { registry } from "@web/core/registry";
import { loadBundle } from "@web/core/assets";
import { useService } from "@web/core/utils/hooks";
import { Component, onMounted, onWillStart, onWillUnmount, useRef, useState } from "@odoo/owl";

const METHOD_COLORS = {
    create: "#28a745",
    write: "#0d6efd",
    unlink: "#dc3545",
    read: "#6c757d",
    view: "#17a2b8",
    print: "#6610f2",
    export: "#fd7e14",
    import: "#20c997",
    archive: "#ffc107",
};

const PERIODS = [
    { value: 7, label: "7 ngày" },
    { value: 30, label: "30 ngày" },
    { value: 90, label: "90 ngày" },
];

export class XbAuditDashboard extends Component {
    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.trendRef = useRef("trendChart");
        this.methodRef = useRef("methodChart");
        this.modelsRef = useRef("modelsChart");
        this.hoursRef = useRef("hoursChart");
        this.charts = [];
        this.state = useState({
            data: null,
            loading: true,
            period: 30,
            seeding: false,
        });

        onWillStart(async () => {
            await loadBundle("web.chartjs_lib");
            await this.loadData();
        });

        onMounted(() => this.renderCharts());
        onWillUnmount(() => this.destroyCharts());
    }

    get periods() {
        return PERIODS;
    }

    get kpis() {
        return this.state.data?.kpis || {};
    }

    formatNumber(value) {
        return new Intl.NumberFormat().format(value || 0);
    }

    changeClass(pct) {
        if (pct == null) {
            return "text-muted";
        }
        return pct >= 0 ? "text-success" : "text-danger";
    }

    changeLabel(pct) {
        if (pct == null) {
            return "—";
        }
        const sign = pct >= 0 ? "+" : "";
        return `${sign}${pct}% vs kỳ trước`;
    }

    async loadData() {
        this.state.loading = true;
        this.destroyCharts();
        this.state.data = await this.orm.call("xb.audit.rule", "get_dashboard_data", [], {
            period_days: this.state.period,
        });
        this.state.loading = false;
        await new Promise((resolve) => requestAnimationFrame(resolve));
        this.renderCharts();
    }

    async onPeriodChange(ev) {
        this.state.period = parseInt(ev.target.value, 10);
        await this.loadData();
    }

    async seedDemo() {
        this.state.seeding = true;
        try {
            const result = await this.orm.call("xb.audit.rule", "seed_analytics_demo", [], {
                days: this.state.period,
                daily_events: 120,
            });
            this.notification.add(
                `Đã tạo ${this.formatNumber(result.created)} bản ghi demo (${result.days} ngày).`,
                { type: "success" }
            );
            await this.loadData();
        } finally {
            this.state.seeding = false;
        }
    }

    openLogs() {
        this.action.doAction("xb_audit_trail.action_xb_audit_logs");
    }

    destroyCharts() {
        for (const chart of this.charts) {
            chart.destroy();
        }
        this.charts = [];
    }

    renderCharts() {
        if (!this.state.data || typeof Chart === "undefined") {
            return;
        }
        this.destroyCharts();
        const { trend, by_method, top_models, peak_hours } = this.state.data;

        if (this.trendRef.el) {
            this.charts.push(
                new Chart(this.trendRef.el, {
                    type: "line",
                    data: {
                        labels: trend.map((d) => d.label),
                        datasets: [
                            {
                                label: "Sự kiện audit",
                                data: trend.map((d) => d.count),
                                borderColor: "#875A7B",
                                backgroundColor: "rgba(135, 90, 123, 0.12)",
                                fill: true,
                                tension: 0.3,
                                pointRadius: periodPointsRadius(trend.length),
                            },
                        ],
                    },
                    options: chartOptions("Sự kiện / ngày"),
                })
            );
        }

        if (this.methodRef.el && by_method.length) {
            this.charts.push(
                new Chart(this.methodRef.el, {
                    type: "doughnut",
                    data: {
                        labels: by_method.map((d) => d.label),
                        datasets: [
                            {
                                data: by_method.map((d) => d.count),
                                backgroundColor: by_method.map(
                                    (d) => METHOD_COLORS[d.method] || "#adb5bd"
                                ),
                            },
                        ],
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: { legend: { position: "bottom" } },
                    },
                })
            );
        }

        if (this.modelsRef.el && top_models.length) {
            this.charts.push(
                new Chart(this.modelsRef.el, {
                    type: "bar",
                    data: {
                        labels: top_models.map((d) => d.name),
                        datasets: [
                            {
                                label: "Sự kiện",
                                data: top_models.map((d) => d.count),
                                backgroundColor: "#0d6efd",
                            },
                        ],
                    },
                    options: {
                        ...chartOptions(""),
                        indexAxis: "y",
                    },
                })
            );
        }

        if (this.hoursRef.el) {
            this.charts.push(
                new Chart(this.hoursRef.el, {
                    type: "bar",
                    data: {
                        labels: peak_hours.filter((_, i) => i % 2 === 0).map((d) => d.label),
                        datasets: [
                            {
                                label: "Theo giờ",
                                data: peak_hours.filter((_, i) => i % 2 === 0).map((d) => d.count),
                                backgroundColor: "#20c997",
                            },
                        ],
                    },
                    options: chartOptions("Giờ cao điểm"),
                })
            );
        }
    }
}

function periodPointsRadius(length) {
    if (length > 60) {
        return 0;
    }
    if (length > 30) {
        return 2;
    }
    return 3;
}

function chartOptions(yLabel) {
    return {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
            y: {
                beginAtZero: true,
                title: yLabel ? { display: true, text: yLabel } : undefined,
            },
        },
    };
}

XbAuditDashboard.template = "xb_audit_trail.Dashboard";

registry.category("actions").add("xb_audit_dashboard", XbAuditDashboard);
