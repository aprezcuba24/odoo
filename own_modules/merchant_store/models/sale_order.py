# Part of Odoo. See LICENSE file for full copyright and licensing details.

from collections import defaultdict

from odoo import SUPERUSER_ID, _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.modules.registry import Registry
from odoo.tools.misc import formatLang

from odoo.addons.order_bridge.listeners.store_state_push_listener import (
    _schedule_store_state_push,
)
from odoo.addons.order_bridge.utils.constant import (
    ORDER_BRIDGE_ALLOWED_STORE_TRANSITIONS,
    STATE_REVIEWING,
)
from odoo.addons.order_bridge.utils.currency import (
    can_convert_currency,
    resolve_order_currency_and_pricelist,
)
from odoo.addons.order_bridge.utils.telegram_client import send_message

from ..utils.telegram_merchant_message import (
    format_merchant_order_created_message,
    format_merchant_order_updated_message,
)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    merchant_id = fields.Many2one(
        'merchant_store.merchant',
        string='Comerciante',
        ondelete='restrict',
        index=True,
        check_company=True,
    )
    client_checkout_id = fields.Char(
        string='Id. checkout cliente',
        copy=False,
        index=True,
        help='Clave de idempotencia que agrupa las subórdenes de un mismo checkout de la app.',
    )
    order_bridge_order_id = fields.Many2one(
        'sale.order',
        string='Pedido Tienda Apk',
        ondelete='set null',
        index=True,
        copy=False,
        help='Pedido propio de Tienda Apk creado en el mismo checkout (opcional).',
    )
    messaging_fee = fields.Monetary(
        string='Mensajería',
        default=0.0,
        currency_field='currency_id',
        copy=False,
        help='Importe de mensajería congelado según el barrio de entrega.',
    )
    messaging_fee_negotiable = fields.Boolean(
        string='Envío a negociar',
        default=False,
        copy=False,
        help='Si está marcado, el envío se negoció después de recibir la orden '
        'y el importe de mensajería puede editarse.',
    )
    amount_total_with_messaging = fields.Monetary(
        string='Total con mensajería',
        compute='_compute_amount_total_with_messaging',
        store=True,
        currency_field='currency_id',
        help='Suma del total de productos y el importe de mensajería.',
    )

    @api.depends('amount_total', 'messaging_fee')
    def _compute_amount_total_with_messaging(self):
        for order in self:
            order.amount_total_with_messaging = (order.amount_total or 0.0) + (
                order.messaging_fee or 0.0
            )

    def _order_bridge_payable_total(self) -> float:
        self.ensure_one()
        total = super()._order_bridge_payable_total()
        if self.merchant_id:
            total += float(self.messaging_fee or 0.0)
        return total

    @api.depends('messaging_fee')
    def _compute_order_bridge_payment_amounts(self):
        return super()._compute_order_bridge_payment_amounts()

    def _order_bridge_markdown_header_lines(self) -> list[str]:
        self.ensure_one()
        if not self.merchant_id:
            return super()._order_bridge_markdown_header_lines()
        return [f'*Comercio:* {self.merchant_id.name}']

    def _order_bridge_markdown_messaging_line(self) -> str:
        self.ensure_one()
        if not self.merchant_id:
            return super()._order_bridge_markdown_messaging_line()
        if self.messaging_fee_negotiable and not self.messaging_fee:
            return '*Mensajería:* A negociar'
        if self.messaging_fee:
            fee = formatLang(self.env, self.messaging_fee, currency_obj=self.currency_id)
            return f'*Mensajería:* {fee}'
        return ''

    def _order_bridge_markdown_total_line(self) -> str:
        self.ensure_one()
        if not self.merchant_id:
            return super()._order_bridge_markdown_total_line()
        if self.messaging_fee_negotiable and not self.messaging_fee:
            total = formatLang(self.env, self.amount_total or 0.0, currency_obj=self.currency_id)
            return f'*Monto total:* {total} + envío'
        total = formatLang(
            self.env,
            self.amount_total_with_messaging or 0.0,
            currency_obj=self.currency_id,
        )
        return f'*Monto total:* {total}'

    _merchant_store_checkout_merchant_unique = models.Constraint(
        'unique(company_id, client_checkout_id, merchant_id)',
        'Ya existe una suborden para este comerciante en el mismo checkout.',
    )

    @api.onchange('merchant_id')
    def _onchange_merchant_id_company(self):
        """Set the order company from the merchant chosen in the form."""
        if self.merchant_id:
            self.company_id = self.merchant_id.company_id
            self.order_bridge_origin = False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._merchant_store_apply_order_isolation_vals(vals)
        return super().create(vals_list)

    def write(self, vals):
        vals = dict(vals)
        self._merchant_store_apply_order_isolation_vals(vals, records=self)
        self._merchant_store_check_messaging_fee_write(vals)
        previous_store_states = (
            {order.id: order.order_bridge_store_state for order in self if order.merchant_id}
            if 'order_bridge_store_state' in vals
            else None
        )
        res = super().write(vals)
        if 'merchant_id' in vals:
            self.mapped('order_line')._merchant_store_check_line_merchant()
        if previous_store_states is not None:
            for order in self.filtered('merchant_id'):
                if (
                    order.partner_id
                    and previous_store_states.get(order.id) != order.order_bridge_store_state
                ):
                    _schedule_store_state_push(order)
        return res

    def _merchant_store_check_messaging_fee_write(self, vals):
        """Block manual messaging_fee edits unless the order is marked negotiable."""
        if 'messaging_fee' not in vals:
            return
        if self.env.context.get('merchant_store_freeze_messaging_fee'):
            return
        for order in self.filtered('merchant_id'):
            negotiable = vals.get('messaging_fee_negotiable', order.messaging_fee_negotiable)
            if negotiable:
                continue
            raise ValidationError(
                _(
                    'El importe de mensajería del pedido %(name)s está congelado '
                    'y solo puede editarse cuando el envío es a negociar.',
                    name=order.display_name,
                )
            )

    @api.model
    def _merchant_store_apply_order_isolation_vals(self, vals, records=None):
        """Align company and clear Tienda Apk origin when the order has a merchant."""
        if 'merchant_id' in vals:
            merchant_id = vals.get('merchant_id')
            if merchant_id:
                merchant = self.env['merchant_store.merchant'].browse(merchant_id)
                vals['company_id'] = merchant.company_id.id
                vals['order_bridge_origin'] = False
            return

        if records is None or not records:
            return

        merchant_orders = records.filtered('merchant_id')
        if not merchant_orders or merchant_orders != records:
            return

        vals['order_bridge_origin'] = False
        companies = merchant_orders.mapped('merchant_id.company_id')
        if len(companies) == 1 and (
            'company_id' in vals
            or any(o.company_id != companies for o in merchant_orders)
        ):
            vals['company_id'] = companies.id

    @api.constrains('merchant_id')
    def _merchant_store_check_merchant_active(self):
        """Block new/changed merchant on inactive merchants; keep existing orders writable."""
        for order in self.with_context(active_test=False):
            merchant = order.merchant_id
            if merchant and not merchant.active:
                raise ValidationError(
                    _(
                        'El comerciante %(merchant)s no está activo.',
                        merchant=merchant.display_name,
                    )
                )

    @api.constrains('merchant_id', 'client_checkout_id', 'order_bridge_order_id')
    def _merchant_store_check_checkout_fields(self):
        for order in self:
            if order.client_checkout_id and not order.merchant_id:
                raise ValidationError(
                    _('El id. de checkout solo aplica a subórdenes de comerciantes.')
                )
            if order.order_bridge_order_id and not order.merchant_id:
                raise ValidationError(
                    _('El enlace a Tienda Apk solo aplica a subórdenes de comerciantes.')
                )
            linked = order.order_bridge_order_id
            if not linked:
                continue
            if linked.merchant_id:
                raise ValidationError(
                    _(
                        'El pedido %(name)s es una suborden y no puede enlazarse '
                        'como pedido de Tienda Apk.',
                        name=linked.display_name,
                    )
                )
            if linked.company_id != order.company_id:
                raise ValidationError(
                    _(
                        'El pedido %(name)s pertenece a otra compañía.',
                        name=linked.display_name,
                    )
                )
            if linked.order_bridge_origin not in ('app', 'admin'):
                raise ValidationError(
                    _(
                        'El pedido %(name)s no es un pedido de Tienda Apk.',
                        name=linked.display_name,
                    )
                )

    @api.constrains('client_checkout_id', 'partner_id', 'order_bridge_order_id', 'company_id')
    def _merchant_store_check_checkout_consistency(self):
        checkouts = {
            (order.company_id.id, order.client_checkout_id)
            for order in self
            if order.client_checkout_id and order.merchant_id
        }
        if not checkouts:
            return
        Order = self.env['sale.order']
        for company_id, checkout_id in checkouts:
            siblings = Order.search([
                ('company_id', '=', company_id),
                ('client_checkout_id', '=', checkout_id),
                ('merchant_id', '!=', False),
            ])
            partners = siblings.mapped('partner_id')
            if len(partners) > 1:
                raise ValidationError(
                    _(
                        'Las subórdenes del checkout %(checkout)s deben compartir el mismo cliente.',
                        checkout=checkout_id,
                    )
                )
            linked = siblings.mapped('order_bridge_order_id')
            if len(linked) > 1:
                raise ValidationError(
                    _(
                        'Las subórdenes del checkout %(checkout)s deben enlazar '
                        'el mismo pedido de Tienda Apk (o ninguno).',
                        checkout=checkout_id,
                    )
                )
            if linked and any(not order.order_bridge_order_id for order in siblings):
                raise ValidationError(
                    _(
                        'Las subórdenes del checkout %(checkout)s deben enlazar '
                        'el mismo pedido de Tienda Apk (o ninguno).',
                        checkout=checkout_id,
                    )
                )

    def _order_bridge_check_store_state_transition(self, old_ss, new_ss):
        self.ensure_one()
        if old_ss == new_ss:
            return
        if self.merchant_id:
            allowed = ORDER_BRIDGE_ALLOWED_STORE_TRANSITIONS.get(old_ss)
            if not allowed or new_ss not in allowed:
                raise UserError(
                    _(
                        'No se puede cambiar el estado tienda de %(old)s a %(new)s en el pedido %(name)s.',
                        old=dict(self._fields['order_bridge_store_state'].selection).get(
                            old_ss, old_ss or ''
                        ),
                        new=dict(self._fields['order_bridge_store_state'].selection).get(
                            new_ss, new_ss or ''
                        ),
                        name=self.display_name,
                    )
                )
            return
        return super()._order_bridge_check_store_state_transition(old_ss, new_ss)

    def _order_bridge_store_customer_snapshot(self):
        """Freeze address snapshot and, for merchant suborders, the neighborhood messaging fee."""
        res = super()._order_bridge_store_customer_snapshot()
        if self.merchant_id:
            negotiable = False
            if not self.env.context.get('merchant_store_include_messaging_fee', True):
                fee = 0.0
            else:
                snap = self.order_bridge_snapshot_address_id.sudo() if res else False
                neighborhood = snap.neighborhood_id if snap else False
                if neighborhood:
                    fee, negotiable = self.merchant_id.sudo().get_messaging_terms(neighborhood)
                else:
                    fee = 0.0
                if (
                    fee
                    and self.currency_id
                    and self.company_id.currency_id
                    and self.currency_id != self.company_id.currency_id
                ):
                    if not can_convert_currency(
                        self.env,
                        self.company_id.currency_id,
                        self.currency_id,
                        self.company_id,
                    ):
                        raise UserError(
                            _(
                                'No hay tasa de cambio configurada para convertir '
                                'la mensajería de %(src)s a %(dst)s.',
                                src=self.company_id.currency_id.name,
                                dst=self.currency_id.name,
                            )
                        )
                    fee = self.company_id.currency_id._convert(
                        fee,
                        self.currency_id,
                        self.company_id,
                        fields.Date.context_today(self),
                    )
            self.sudo().with_context(merchant_store_freeze_messaging_fee=True).write({
                'messaging_fee': fee,
                'messaging_fee_negotiable': negotiable,
            })
        return res

    def _order_bridge_schedule_order_created_notification(self):
        """Send Telegram for merchant suborders created via checkout API."""
        self.ensure_one()
        if not self.merchant_id:
            return super()._order_bridge_schedule_order_created_notification()
        if not self.env.context.get('merchant_store_api_checkout'):
            return
        order_id = self.id
        dbname = self.env.cr.dbname

        @self.env.cr.postcommit.add
        def _send_merchant_order_created_telegram():
            with Registry(dbname).cursor() as cr:
                order = api.Environment(cr, SUPERUSER_ID, {})['sale.order'].browse(order_id).exists()
                if order and order.merchant_id:
                    text = format_merchant_order_created_message(order)
                    send_message(text, order_ref=order.name, company=order.company_id)

    def _order_bridge_schedule_order_updated_notification(self):
        """Send Telegram update for merchant suborders when lines are appended."""
        self.ensure_one()
        if not self.merchant_id:
            return super()._order_bridge_schedule_order_updated_notification()
        order_id = self.id
        dbname = self.env.cr.dbname

        @self.env.cr.postcommit.add
        def _send_merchant_order_updated_telegram():
            with Registry(dbname).cursor() as cr:
                order = api.Environment(cr, SUPERUSER_ID, {})['sale.order'].browse(order_id).exists()
                if order and order.merchant_id:
                    text = format_merchant_order_updated_message(order)
                    send_message(text, order_ref=order.name, company=order.company_id)

    def action_confirm(self):
        merchant_orders = self.filtered('merchant_id')
        if merchant_orders:
            raise UserError(
                _(
                    'No se puede confirmar la suborden %(name)s. '
                    'Las órdenes de comerciantes no se confirman en esta fase.',
                    name=merchant_orders[0].display_name,
                )
            )
        return super().action_confirm()

    @api.model
    def merchant_store_find_idempotent_checkout(self, company, partner, client_checkout_id, device=None):
        """Return existing merchant suborders for this checkout key, or empty."""
        checkout_id = (client_checkout_id or '').strip()
        if not checkout_id:
            return self.browse()
        existing = self.search([
            ('company_id', '=', company.id),
            ('client_checkout_id', '=', checkout_id),
            ('merchant_id', '!=', False),
        ])
        if existing:
            return existing
        if not device:
            return self.browse()
        links = self.env['order_bridge.client_order'].sudo().search([
            ('device_id', '=', device.id),
            ('client_key', '=', checkout_id),
            ('order_id.merchant_id', '!=', False),
            ('order_id.company_id', '=', company.id),
        ])
        orders = links.mapped('order_id').filtered(
            lambda o: o.partner_id == partner and o.merchant_id
        )
        return orders

    @api.model
    def merchant_store_find_open_reviewing(
        self,
        device,
        partner,
        company,
        merchant,
        pricelist,
        payment_method,
        client_purchase_id=None,
    ):
        """Return the newest reviewing draft suborder for this merchant, or empty."""
        domain = [
            ('merchant_id', '=', merchant.id),
            ('partner_id', '=', partner.id),
            ('company_id', '=', company.id),
            ('order_bridge_store_state', '=', STATE_REVIEWING),
            ('state', '=', 'draft'),
            ('locked', '=', False),
            ('pricelist_id', '=', pricelist.id),
            ('order_bridge_payment_mode', '=', payment_method or 'offline'),
        ]
        if device:
            domain.append(('order_bridge_device_id', '=', device.id))
        candidates = self.search(domain, order='date_order desc, id desc')
        purchase_id = (client_purchase_id or '').strip() or False
        for order in candidates:
            if order._order_bridge_has_open_payment_attempt():
                continue
            existing_purchase = (order.order_bridge_purchase_id or '').strip() or False
            if existing_purchase and purchase_id and existing_purchase != purchase_id:
                continue
            return order
        return self.browse()

    @api.model
    def merchant_store_checkout(
        self,
        company,
        partner,
        client_checkout_id,
        lines,
        order_bridge_order=None,
        payment_method='offline',
        client_purchase_id=None,
        include_messaging_fee=True,
        device=None,
        digital_payment=False,
    ):
        """Split merchant lines into one draft suborder per merchant (idempotent).

        ``lines`` is a sequence of dicts with ``product_id`` and ``qty``.
        If suborders for ``client_checkout_id`` already exist in ``company``, they
        are returned unchanged (first call wins). Otherwise each merchant's lines
        are appended to that merchant's open reviewing suborder when compatible.
        """
        company.ensure_one()
        partner.ensure_one()
        checkout_id = (client_checkout_id or '').strip()
        if not checkout_id:
            raise UserError(_('El id. de checkout es obligatorio.'))
        if not lines:
            raise UserError(_('El checkout no tiene líneas.'))

        existing = self.merchant_store_find_idempotent_checkout(
            company, partner, checkout_id, device=device,
        )
        if existing:
            return existing

        linked = order_bridge_order
        if linked is not None and linked:
            linked.ensure_one()
            self._merchant_store_validate_linked_order(company, linked)
        else:
            linked = self.browse()

        by_merchant = self._merchant_store_group_checkout_lines(company, lines)
        all_products = [
            product
            for merchant_lines in by_merchant.values()
            for product, _qty in merchant_lines
        ]
        _target_currency, pricelist = resolve_order_currency_and_pricelist(
            self.env,
            company,
            partner,
            all_products,
            payment_method=payment_method,
        )
        Order = self.with_company(company).with_context(
            merchant_store_api_checkout=True,
            merchant_store_include_messaging_fee=bool(include_messaging_fee),
        )
        result = Order.browse()
        for merchant, merchant_lines in by_merchant.items():
            # Append only when the APK device is known so retries can register
            # client_checkout_id against that device (model call sites without a
            # device keep creating a new suborder per checkout).
            open_order = Order.browse()
            if device:
                open_order = Order.merchant_store_find_open_reviewing(
                    device,
                    partner,
                    company,
                    merchant,
                    pricelist,
                    payment_method,
                    client_purchase_id=client_purchase_id,
                )
            if open_order:
                append_lines = [
                    {'product_id': product.id, 'qty': qty}
                    for product, qty in merchant_lines
                ]
                open_order.order_bridge_append_lines(
                    append_lines,
                    device=device,
                    client_key=checkout_id,
                    digital_payment=bool(digital_payment),
                    client_purchase_id=client_purchase_id,
                )
                if linked and not open_order.order_bridge_order_id:
                    open_order._merchant_store_link_reviewing_siblings(linked)
                result |= open_order
                continue

            vals = {
                'partner_id': partner.id,
                'merchant_id': merchant.id,
                'company_id': company.id,
                'pricelist_id': pricelist.id,
                'client_checkout_id': checkout_id,
                'order_bridge_payment_mode': payment_method,
                'order_bridge_digital_payment': bool(digital_payment),
                'order_line': [
                    Command.create({
                        'product_id': product.id,
                        'product_uom_qty': qty,
                    })
                    for product, qty in merchant_lines
                ],
            }
            if linked:
                vals['order_bridge_order_id'] = linked.id
            if client_purchase_id:
                vals['order_bridge_purchase_id'] = client_purchase_id
            if device:
                vals['order_bridge_device_id'] = device.id
            result |= Order.create(vals)
        return result

    def _merchant_store_link_reviewing_siblings(self, linked):
        """Attach ``linked`` to this suborder and same-checkout siblings without a link."""
        self.ensure_one()
        if not linked or self.order_bridge_order_id:
            return
        if self.client_checkout_id:
            siblings = self.search([
                ('company_id', '=', self.company_id.id),
                ('client_checkout_id', '=', self.client_checkout_id),
                ('merchant_id', '!=', False),
            ])
        else:
            siblings = self
        existing_links = siblings.mapped('order_bridge_order_id')
        if existing_links:
            return
        siblings.write({'order_bridge_order_id': linked.id})

    @api.model
    def _merchant_store_validate_linked_order(self, company, linked):
        if linked.merchant_id:
            raise UserError(
                _(
                    'El pedido %(name)s es una suborden y no puede enlazarse '
                    'como pedido de Tienda Apk.',
                    name=linked.display_name,
                )
            )
        if linked.company_id != company:
            raise UserError(
                _(
                    'El pedido %(name)s pertenece a otra compañía.',
                    name=linked.display_name,
                )
            )
        if linked.order_bridge_origin not in ('app', 'admin'):
            raise UserError(
                _(
                    'El pedido %(name)s no es un pedido de Tienda Apk.',
                    name=linked.display_name,
                )
            )

    @api.model
    def _merchant_store_group_checkout_lines(self, company, lines):
        Product = self.env['product.product'].sudo()
        by_merchant = defaultdict(list)
        for line in lines:
            product_id = line.get('product_id') if isinstance(line, dict) else None
            qty = line.get('qty') if isinstance(line, dict) else None
            if not product_id or not qty:
                raise UserError(_('Cada línea del checkout necesita producto y cantidad.'))
            product = Product.browse(product_id).exists()
            if not product:
                raise UserError(
                    _('El producto %(product_id)s no existe.', product_id=product_id)
                )
            tmpl = product.product_tmpl_id
            merchant = tmpl.merchant_id
            if not merchant:
                raise UserError(
                    _(
                        'El producto %(product)s no pertenece a un comerciante.',
                        product=product.display_name,
                    )
                )
            if not merchant.active:
                raise UserError(
                    _(
                        'El comerciante %(merchant)s no está activo.',
                        merchant=merchant.display_name,
                    )
                )
            if tmpl.company_id and tmpl.company_id != company:
                raise UserError(
                    _(
                        'El producto %(product)s pertenece a otra compañía.',
                        product=product.display_name,
                    )
                )
            if merchant.company_id != company:
                raise UserError(
                    _(
                        'El producto %(product)s pertenece a otra compañía.',
                        product=product.display_name,
                    )
                )
            by_merchant[merchant].append((product, qty))
        return by_merchant


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    @api.constrains('order_id', 'product_id')
    def _merchant_store_check_line_merchant(self):
        for line in self.with_context(active_test=False):
            if line.display_type or not line.product_id:
                continue
            order_merchant = line.order_id.merchant_id
            product_merchant = line.product_id.product_tmpl_id.merchant_id
            if order_merchant and product_merchant != order_merchant:
                raise ValidationError(
                    _(
                        'El producto %(product)s no pertenece al comerciante %(merchant)s '
                        'del pedido %(order)s.',
                        product=line.product_id.display_name,
                        merchant=order_merchant.display_name,
                        order=line.order_id.display_name,
                    )
                )
            if product_merchant and not order_merchant:
                raise ValidationError(
                    _(
                        'El producto %(product)s pertenece al comerciante %(merchant)s '
                        'y no puede entrar en un pedido sin comerciante.',
                        product=line.product_id.display_name,
                        merchant=product_merchant.display_name,
                    )
                )
            if product_merchant and not product_merchant.active:
                raise ValidationError(
                    _(
                        'El comerciante %(merchant)s no está activo.',
                        merchant=product_merchant.display_name,
                    )
                )
