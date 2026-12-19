# Part of Odoo. See LICENSE file for full copyright and licensing details.

from unittest.mock import MagicMock, patch

from odoo import Command
from odoo.tests.common import TransactionCase, tagged

from odoo.addons.order_bridge.utils import push_product_message as push_mod



@tagged('post_install', '-at_install')
class TestProductVisiblePush(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.other_company = cls.env['res.company'].create({'name': 'Otra Tienda Push'})
        cls.warehouse = cls.env['stock.warehouse'].search(
            [('company_id', '=', cls.company.id)], limit=1,
        )
        cls.stock_location = cls.warehouse.lot_stock_id

        cls.partner_apk = cls.env['res.partner'].create({
            'name': 'Cliente APK',
            'phone': '+5351110001',
            'company_id': cls.company.id,
        })
        cls.device_apk = cls.env['order_bridge.device'].create({
            'device_key': 'prod-push-apk-1',
            'partner_id': cls.partner_apk.id,
            'company_id': cls.company.id,
            'phone': cls.partner_apk.phone,
            'client_channel': 'apk',
            'active': True,
        })

        cls.partner_apk_inactive = cls.env['res.partner'].create({
            'name': 'Cliente APK Inactivo',
            'phone': '+5351110004',
            'company_id': cls.company.id,
        })
        cls.device_apk_inactive = cls.env['order_bridge.device'].create({
            'device_key': 'prod-push-apk-inactive-1',
            'partner_id': cls.partner_apk_inactive.id,
            'company_id': cls.company.id,
            'phone': cls.partner_apk_inactive.phone,
            'client_channel': 'apk',
            'active': False,
        })

        cls.partner_web = cls.env['res.partner'].create({
            'name': 'Cliente Web',
            'phone': '+5351110002',
            'company_id': cls.company.id,
        })
        cls.device_web = cls.env['order_bridge.device'].create({
            'device_key': 'prod-push-web-1',
            'partner_id': cls.partner_web.id,
            'company_id': cls.company.id,
            'phone': cls.partner_web.phone,
            'client_channel': 'web',
            'active': True,
        })

        cls.partner_other = cls.env['res.partner'].create({
            'name': 'Cliente Otra Compañía',
            'phone': '+5351110003',
            'company_id': cls.other_company.id,
        })
        cls.device_other = cls.env['order_bridge.device'].create({
            'device_key': 'prod-push-other-1',
            'partner_id': cls.partner_other.id,
            'company_id': cls.other_company.id,
            'phone': cls.partner_other.phone,
            'client_channel': 'apk',
            'active': True,
        })

    def _clear_pending(self):
        self.env.cr.postcommit.data.pop(push_mod._POSTCOMMIT_KEY, None)

    def _pending_candidates(self):
        return set(self.env.cr.postcommit.data.get(push_mod._POSTCOMMIT_KEY) or set())

    def test_create_visible_schedules_and_hidden_does_not(self):
        self._clear_pending()
        hidden = self.env['product.template'].create({
            'name': 'Producto Oculto',
            'type': 'service',
            'sale_ok': True,
            'list_price': 10.0,
            'company_id': self.company.id,
            'order_bridge_visible': False,
        })
        self.assertNotIn((hidden.id, self.company.id), self._pending_candidates())

        visible = self.env['product.template'].create({
            'name': 'Producto Visible Alta',
            'type': 'service',
            'sale_ok': True,
            'list_price': 25.0,
            'company_id': self.company.id,
            'order_bridge_visible': True,
        })
        self.assertIn((visible.id, self.company.id), self._pending_candidates())

    def test_write_visibility_transitions(self):
        tmpl = self.env['product.template'].create({
            'name': 'Producto Transición',
            'type': 'service',
            'sale_ok': True,
            'list_price': 15.0,
            'company_id': self.company.id,
            'order_bridge_visible': False,
        })
        self._clear_pending()

        tmpl.write({'order_bridge_visible': True})
        self.assertIn((tmpl.id, self.company.id), self._pending_candidates())

        # Already visible -> no new candidate
        self._clear_pending()
        tmpl.write({'order_bridge_visible': True, 'list_price': 20.0})
        self.assertEqual(self._pending_candidates(), set())

        # Visible -> hidden -> no candidate
        self._clear_pending()
        tmpl.write({'order_bridge_visible': False})
        self.assertEqual(self._pending_candidates(), set())

    def test_stock_replenishment_from_zero_to_positive_schedules_push(self):
        tmpl = self.env['product.template'].create({
            'name': 'Producto Almacenable',
            'type': 'consu',
            'is_storable': True,
            'sale_ok': True,
            'list_price': 50.0,
            'company_id': self.company.id,
            'order_bridge_visible': True,
        })
        variant = tmpl.product_variant_id
        self._clear_pending()

        # 0 -> 5 triggers push
        self.env['stock.quant']._update_available_quantity(
            variant, self.stock_location, 5.0,
        )
        self.assertIn((tmpl.id, self.company.id), self._pending_candidates())

        # 5 -> 10 does NOT trigger push
        self._clear_pending()
        self.env['stock.quant']._update_available_quantity(
            variant, self.stock_location, 5.0,
        )
        self.assertEqual(self._pending_candidates(), set())

    def test_stock_replenishment_on_hidden_product_does_not_schedule(self):
        tmpl = self.env['product.template'].create({
            'name': 'Producto Almacenable Oculto',
            'type': 'consu',
            'is_storable': True,
            'sale_ok': True,
            'list_price': 50.0,
            'company_id': self.company.id,
            'order_bridge_visible': False,
        })
        variant = tmpl.product_variant_id
        self._clear_pending()

        self.env['stock.quant']._update_available_quantity(
            variant, self.stock_location, 5.0,
        )
        self.assertEqual(self._pending_candidates(), set())

    def test_visibility_and_stock_same_transaction_deduplicated(self):
        self._clear_pending()
        tmpl = self.env['product.template'].create({
            'name': 'Producto Combo Transacción',
            'type': 'consu',
            'is_storable': True,
            'sale_ok': True,
            'list_price': 40.0,
            'company_id': self.company.id,
            'order_bridge_visible': True,
        })
        self.env['stock.quant']._update_available_quantity(
            tmpl.product_variant_id, self.stock_location, 3.0,
        )
        items = push_mod._deduplicate_candidates(self._pending_candidates())
        matching = [item for item in items if item[0] == tmpl.id]
        self.assertEqual(matching, [(tmpl.id, self.company.id)])

    @patch(
        'odoo.addons.order_bridge.models.fcm.OrderBridgeFcm.send_to_partner_ids',
        return_value={'sent_batches': 1, 'token_count': 1},
    )
    @patch('odoo.addons.order_bridge.utils.push_product_message.api.Environment')
    @patch('odoo.addons.order_bridge.utils.push_product_message.Registry')
    def test_postcommit_sends_fcm_only_to_company_apk_devices(
        self, mock_registry, mock_environment, mock_send,
    ):
        self._clear_pending()
        # Dedicated company: the shared test DB can already have APK devices on
        # env.company (live API / leftover HttpCase data).
        push_company = self.env['res.company'].create({'name': 'Push Target Co'})
        partner_apk = self.env['res.partner'].create({
            'name': 'Cliente APK Target',
            'phone': '+5351110101',
            'company_id': push_company.id,
        })
        self.env['order_bridge.device'].create({
            'device_key': 'prod-push-apk-target-1',
            'partner_id': partner_apk.id,
            'company_id': push_company.id,
            'phone': partner_apk.phone,
            'client_channel': 'apk',
            'active': True,
        })
        partner_apk_inactive = self.env['res.partner'].create({
            'name': 'Cliente APK Target Inactivo',
            'phone': '+5351110104',
            'company_id': push_company.id,
        })
        self.env['order_bridge.device'].create({
            'device_key': 'prod-push-apk-target-inactive-1',
            'partner_id': partner_apk_inactive.id,
            'company_id': push_company.id,
            'phone': partner_apk_inactive.phone,
            'client_channel': 'apk',
            'active': False,
        })
        partner_web = self.env['res.partner'].create({
            'name': 'Cliente Web Target',
            'phone': '+5351110102',
            'company_id': push_company.id,
        })
        self.env['order_bridge.device'].create({
            'device_key': 'prod-push-web-target-1',
            'partner_id': partner_web.id,
            'company_id': push_company.id,
            'phone': partner_web.phone,
            'client_channel': 'web',
            'active': True,
        })

        categ = self.env['product.category'].create({'name': 'Postres'})
        tmpl = self.env['product.template'].create({
            'name': 'Helado de chocolate',
            'type': 'service',
            'sale_ok': True,
            'list_price': 250.0,
            'categ_id': categ.id,
            'description_sale': 'Crema artesanal con cacao',
            'company_id': push_company.id,
            'order_bridge_visible': True,
        })
        callback = self.env.cr.postcommit._funcs[-1]

        mock_cr = MagicMock()
        mock_registry.return_value.cursor.return_value.__enter__.return_value = mock_cr
        mock_registry.return_value.cursor.return_value.__exit__.return_value = False
        mock_environment.return_value = self.env

        callback()
        mock_send.assert_called_once()
        args, kwargs = mock_send.call_args
        partner_ids, title, body = args[0], args[1], args[2]
        self.assertEqual(
            set(partner_ids),
            {partner_apk.id, partner_apk_inactive.id},
        )
        self.assertNotIn(partner_web.id, partner_ids)
        self.assertNotIn(self.partner_apk.id, partner_ids)
        self.assertNotIn(self.partner_web.id, partner_ids)
        self.assertNotIn(self.partner_other.id, partner_ids)
        self.assertFalse(kwargs.get('active_devices_only', True))
        self.assertEqual(title, 'Producto disponible')
        self.assertIn('Helado de chocolate', body)
        self.assertIn('250', body)
        self.assertIn('Postres', body)
        self.assertIn('Crema artesanal con cacao', body)
        self.assertEqual(
            kwargs['data'],
            {
                'type': 'product_available',
                'product_id': str(tmpl.product_variant_id.id),
                'route': f'/{tmpl.product_variant_id.id}',
            },
        )

    @patch(
        'odoo.addons.order_bridge.models.fcm.OrderBridgeFcm.send_to_partner_ids',
        return_value={'sent_batches': 1, 'token_count': 1},
    )
    def test_dispatch_skips_storable_without_stock(self, mock_send):
        tmpl = self.env['product.template'].create({
            'name': 'Sin Stock',
            'type': 'consu',
            'is_storable': True,
            'sale_ok': True,
            'list_price': 100.0,
            'company_id': self.company.id,
            'order_bridge_visible': True,
        })
        push_mod._dispatch_product_available_push(self.env, tmpl.id, self.company.id)
        mock_send.assert_not_called()

    @patch(
        'odoo.addons.order_bridge.models.fcm.OrderBridgeFcm.send_to_partner_ids',
        return_value={'sent_batches': 1, 'token_count': 1},
    )
    def test_dispatch_route_uses_lowest_sellable_variant_id(self, mock_send):
        attr = self.env['product.attribute'].create({
            'name': 'Color Push Main',
            'create_variant': 'always',
        })
        val_a = self.env['product.attribute.value'].create({
            'name': 'Rojo Push',
            'attribute_id': attr.id,
        })
        val_b = self.env['product.attribute.value'].create({
            'name': 'Azul Push',
            'attribute_id': attr.id,
        })
        tmpl = self.env['product.template'].create({
            'name': 'Camisa Push Variantes',
            'type': 'consu',
            'is_storable': True,
            'sale_ok': True,
            'list_price': 80.0,
            'company_id': self.company.id,
            'order_bridge_visible': True,
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': attr.id,
                    'value_ids': [Command.set([val_a.id, val_b.id])],
                }),
            ],
        })
        variants = tmpl.product_variant_ids.sorted('id')
        self.assertEqual(len(variants), 2)
        first_v, second_v = variants[0], variants[1]
        self.env['stock.quant']._update_available_quantity(
            first_v, self.stock_location, 2.0,
        )
        self.env['stock.quant']._update_available_quantity(
            second_v, self.stock_location, 5.0,
        )

        push_mod._dispatch_product_available_push(self.env, tmpl.id, self.company.id)
        mock_send.assert_called_once()
        data = mock_send.call_args.kwargs['data']
        self.assertEqual(data['product_id'], str(first_v.id))
        self.assertEqual(data['route'], f'/{first_v.id}')

    @patch(
        'odoo.addons.order_bridge.models.fcm.OrderBridgeFcm.send_to_partner_ids',
        return_value={'sent_batches': 1, 'token_count': 1},
    )
    @patch('odoo.addons.order_bridge.utils.push_product_message.api.Environment')
    @patch('odoo.addons.order_bridge.utils.push_product_message.Registry')
    def test_attribute_write_reschedules_push_to_new_main_variant(
        self, mock_registry, mock_environment, mock_send,
    ):
        self._clear_pending()
        tmpl = self.env['product.template'].create({
            'name': 'Producto Luego Variantes',
            'type': 'service',
            'sale_ok': True,
            'list_price': 30.0,
            'company_id': self.company.id,
            'order_bridge_visible': True,
        })
        old_variant_id = tmpl.product_variant_id.id
        self._clear_pending()

        attr = self.env['product.attribute'].create({
            'name': 'Talla Push Later',
            'create_variant': 'always',
        })
        val_s = self.env['product.attribute.value'].create({
            'name': 'S Push',
            'attribute_id': attr.id,
        })
        val_m = self.env['product.attribute.value'].create({
            'name': 'M Push',
            'attribute_id': attr.id,
        })
        tmpl.write({
            'attribute_line_ids': [
                Command.create({
                    'attribute_id': attr.id,
                    'value_ids': [Command.set([val_s.id, val_m.id])],
                }),
            ],
        })
        self.assertIn((tmpl.id, self.company.id), self._pending_candidates())

        new_variants = tmpl.product_variant_ids.sorted('id')
        self.assertEqual(len(new_variants), 2)
        main_id = new_variants[0].id
        self.assertNotEqual(main_id, old_variant_id)
        self.assertNotIn(old_variant_id, new_variants.ids)

        callback = self.env.cr.postcommit._funcs[-1]

        mock_cr = MagicMock()
        mock_registry.return_value.cursor.return_value.__enter__.return_value = mock_cr
        mock_registry.return_value.cursor.return_value.__exit__.return_value = False
        mock_environment.return_value = self.env

        callback()
        mock_send.assert_called_once()
        data = mock_send.call_args.kwargs['data']
        self.assertEqual(data['product_id'], str(main_id))
        self.assertEqual(data['route'], f'/{main_id}')

