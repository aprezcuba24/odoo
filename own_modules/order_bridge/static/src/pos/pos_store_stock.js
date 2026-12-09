import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { PosStore } from "@point_of_sale/app/services/pos_store";
import {
    assertPosFreeStock,
    buildQtyByProduct,
    fetchPosStockShortages,
    isProductStorable,
    showShortageDialog,
} from "./stock_check";

function floorToUom(qty, rounding) {
    if (!(qty > 0)) {
        return 0;
    }
    const step = rounding > 0 ? rounding : 1;
    const floored = Math.floor(qty / step + 1e-9) * step;
    const decimals = Math.max(0, Math.ceil(-Math.log10(step)));
    return Number(floored.toFixed(decimals));
}

function snapshotOrderLineQtys(order) {
    return (order?.lines || []).map((line) => ({
        uuid: line.uuid,
        qty: line.getQuantity?.() ?? line.qty,
    }));
}

function revertOrderLinesToSnapshot(order, snapshot) {
    const prevByUuid = Object.fromEntries(snapshot.map((s) => [s.uuid, s.qty]));
    for (const line of [...(order.lines || [])]) {
        if (!(line.uuid in prevByUuid)) {
            order.removeOrderline(line);
            continue;
        }
        const prevQty = prevByUuid[line.uuid];
        const currentQty = line.getQuantity?.() ?? line.qty;
        if (currentQty !== prevQty) {
            line.setQuantity(prevQty, true);
        }
    }
}

patch(PosStore.prototype, {
    async addLineToOrder(vals, order, opts = {}, configure = true) {
        const productTmpl =
            typeof vals.product_tmpl_id === "number"
                ? this.data.models["product.template"].get(vals.product_tmpl_id)
                : vals.product_tmpl_id;
        const maybeCombo =
            productTmpl?.isCombo?.() || (productTmpl?.combo_ids?.length ?? 0) > 0;
        const draftQty = vals.qty ?? (order.preset_id?.is_return ? -1 : 1);
        // Only resolve a draft variant when it is already known. Configurable templates
        // open the configurator in super.addLineToOrder; checking product_variant_ids[0]
        // would block the whole product if that first variant is out of stock.
        const knownVariant =
            vals.product_id ||
            opts.presetVariant ||
            (!productTmpl?.isConfigurable?.() && productTmpl?.product_variant_ids?.[0]);
        const productId = knownVariant?.id ?? knownVariant;
        const isWeighted =
            Boolean(productTmpl?.to_weight) && Boolean(this.config.iface_electronic_scale);

        // Early check for simple storable adds (avoids creating then rolling back).
        const product = productId ? this.models["product.product"].get(productId) : null;
        if (
            !maybeCombo &&
            !isWeighted &&
            productId &&
            draftQty > 0 &&
            isProductStorable(product)
        ) {
            const qtyByProduct = buildQtyByProduct(order, {
                extraLines: [{ product_id: productId, qty: draftQty }],
            });
            const check = await fetchPosStockShortages(this, qtyByProduct);
            if (!check.ok) {
                const shortages = check.products || [];
                const singleShortage =
                    shortages.length === 1 && shortages[0].product_id === productId
                        ? shortages[0]
                        : null;
                if (singleShortage && vals.qty == null) {
                    const alreadyOnOrder = buildQtyByProduct(order).get(productId) || 0;
                    const remaining = floorToUom(
                        singleShortage.available_qty - alreadyOnOrder,
                        product?.uom_id?.rounding
                    );
                    if (remaining > 0) {
                        vals = { ...vals, qty: remaining };
                        const uomName = product?.uom_id?.name;
                        const message = uomName
                            ? _t(
                                  "Solo quedan %(qty)s %(uom)s de %(name)s; se añadió la cantidad disponible",
                                  {
                                      qty: remaining,
                                      uom: uomName,
                                      name: singleShortage.display_name,
                                  }
                              )
                            : _t(
                                  "Solo quedan %(qty)s de %(name)s; se añadió la cantidad disponible",
                                  {
                                      qty: remaining,
                                      name: singleShortage.display_name,
                                  }
                              );
                        this.notification.add(message, { type: "warning" });
                    } else {
                        showShortageDialog(this, shortages);
                        return;
                    }
                } else {
                    showShortageDialog(this, shortages);
                    return;
                }
            }
        }

        const snapshot = snapshotOrderLineQtys(order);
        const line = await super.addLineToOrder(vals, order, opts, configure);
        if (!line) {
            return line;
        }

        // Combo / weight / race after early check: verify final ticket and restore on failure.
        if (!(await assertPosFreeStock(this, buildQtyByProduct(order)))) {
            revertOrderLinesToSnapshot(order, snapshot);
            return;
        }
        return line;
    },
});
