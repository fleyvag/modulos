/** @odoo-module **/

import { registry } from "@web/core/registry";
import { ProgressBarField, progressBarField } from "@web/views/fields/progress_bar/progress_bar_field";
import { onMounted, onWillUnmount } from "@odoo/owl";

const REFRESH_DELAY = 3000;

/** Barra de progreso que se actualiza sola mientras el proceso sigue activo. */
export class LiveProgressBarField extends ProgressBarField {
    setup() {
        super.setup();
        onMounted(() => this.scheduleRefresh());
        onWillUnmount(() => {
            this.stopped = true;
            clearTimeout(this.timer);
        });
    }

    scheduleRefresh() {
        const { state } = this.props.record.data;
        if (!this.stopped && ["pending", "running"].includes(state)) {
            this.timer = setTimeout(() => this.refresh(), REFRESH_DELAY);
        }
    }

    async refresh() {
        try {
            await this.props.record.load();
        } finally {
            this.scheduleRefresh();
        }
    }
}

registry.category("fields").add("live_progressbar", {
    ...progressBarField,
    component: LiveProgressBarField,
});
