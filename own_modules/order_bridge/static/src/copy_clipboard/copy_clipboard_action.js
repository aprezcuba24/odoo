/** @odoo-module **/

import { browser } from "@web/core/browser/browser";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";

async function copyToClipboardAction(env, action) {
    const params = action.params || {};
    const text = params.text || "";
    const title = params.title || _t("Copiado al portapapeles");
    const notification = env.services.notification;

    if (!text) {
        return;
    }

    try {
        await browser.navigator.clipboard.writeText(text);
        notification.add(title, { type: "success" });
    } catch {
        notification.add(_t("No se pudo copiar al portapapeles."), {
            type: "danger",
        });
    }
}

registry
    .category("actions")
    .add("order_bridge.copy_to_clipboard", copyToClipboardAction);
