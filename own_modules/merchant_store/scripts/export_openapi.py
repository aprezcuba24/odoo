#!/usr/bin/env python3
# Part of Odoo. See LICENSE file for full copyright and licensing details.
"""Genera la especificación OpenAPI 3.1 para Comercios a partir de modelos Pydantic (sin importar Odoo)."""

from __future__ import annotations

import importlib.util
import json
import sys
from importlib import import_module
from pathlib import Path
from typing import Any

from pydantic import BaseModel


def _ensure_repo_and_addons_on_path():
    """Permite importar ``odoo.addons.*`` al generar la spec fuera de odoo-bin."""
    repo = Path(__file__).resolve().parent.parent.parent.parent
    rs = str(repo)
    if rs not in sys.path:
        sys.path.insert(0, rs)
    import odoo.addons  # noqa: PLC0415

    paths = list(odoo.addons.__path__)
    for rel in ('own_modules', 'addons'):
        p = str(repo / rel)
        if p not in paths:
            paths.append(p)
    odoo.addons.__path__ = paths  # type: ignore[misc]


def load_merchant_store_schemas():
    """Import ``merchant_store.schemas`` sin requerir ``odoo-bin``."""
    _ensure_repo_and_addons_on_path()
    module_root = Path(__file__).resolve().parent.parent
    schema_dir = module_root / 'schemas'
    pkg_name = 'merchant_store_schemas_export'
    spec = importlib.util.spec_from_file_location(
        pkg_name,
        schema_dir / '__init__.py',
        submodule_search_locations=[str(schema_dir)],
    )
    if spec is None or spec.loader is None:
        raise RuntimeError('Cannot load schemas package')
    pkg = importlib.util.module_from_spec(spec)
    pkg.__path__ = [str(schema_dir)]
    pkg.__name__ = pkg_name
    pkg.__package__ = pkg_name
    sys.modules[pkg_name] = pkg
    spec.loader.exec_module(pkg)
    return pkg_name


def _models_from_module(module: object) -> list[type[BaseModel]]:
    out: list[type[BaseModel]] = []
    for attr in sorted(dir(module)):
        obj = getattr(module, attr)
        if isinstance(obj, type) and issubclass(obj, BaseModel) and obj is not BaseModel:
            out.append(obj)
    return out


def merge_components(models: list[type[BaseModel]]) -> dict[str, Any]:
    """Flatten Pydantic JSON schemas into OpenAPI ``components/schemas``."""
    registry: dict[str, Any] = {}
    for m in models:
        name = m.__name__
        schema = m.model_json_schema(ref_template='#/components/schemas/{model}')
        defs = schema.pop('$defs', None) or {}
        for dname, dschema in defs.items():
            if dname not in registry:
                registry[dname] = dschema
        registry[name] = schema
    return registry


def _ref(name: str) -> dict[str, str]:
    return {'$ref': f'#/components/schemas/{name}'}


def _ok(schema_name: str, description: str | None = None) -> dict[str, Any]:
    return {
        'description': description or 'Respuesta correcta',
        'content': {'application/json': {'schema': _ref(schema_name)}},
    }


def _one_of(names: list[str], description: str) -> dict[str, Any]:
    return {
        'description': description,
        'content': {
            'application/json': {'schema': {'oneOf': [_ref(n) for n in names]}},
        },
    }


_ADMIN_MERCHANT_ID_QUERY = {
    'name': 'merchant_id',
    'in': 'query',
    'required': False,
    'description': (
        'Comercio a operar, activo o deshabilitado. Opcional si la cuenta tiene un '
        'solo comercio asignado; obligatorio si tiene varios. Un comercio no '
        'asignado responde 404.'
    ),
    'schema': {'type': 'integer', 'exclusiveMinimum': 0},
}


def _admin_path_id(name: str) -> dict[str, Any]:
    return {
        'name': name,
        'in': 'path',
        'required': True,
        'schema': {'type': 'integer'},
    }


def _admin_json_body(schema_name: str) -> dict[str, Any]:
    return {
        'required': True,
        'content': {'application/json': {'schema': _ref(schema_name)}},
    }


def build_admin_spec(pkg_name: str) -> dict[str, Any]:
    """OpenAPI 3.1 de la API de administración de comercios."""
    admin = import_module('.admin', package=pkg_name)
    responses = import_module('.responses', package=pkg_name)
    bridge_responses = import_module('odoo.addons.order_bridge.schemas.responses')
    bridge_constants = import_module('odoo.addons.order_bridge.utils.constant')

    models = (
        _models_from_module(admin)
        + [
            responses.SimpleErrorResponse,
            responses.MessageErrorResponse,
            bridge_responses.UnauthorizedErrorResponse,
            bridge_responses.ValidationErrorResponse,
        ]
    )
    components: dict[str, Any] = {'schemas': merge_components(models)}
    components['securitySchemes'] = {
        'adminBearer': {
            'type': 'http',
            'scheme': 'bearer',
            'description': (
                'Clave de alcance `merchant_store_admin` emitida por '
                '`POST /api/merchant_store/admin/login` '
                '(`Authorization: Bearer <access_token>`). '
                'El Bearer de dispositivo de la API de cliente no autentica estas rutas.'
            ),
        },
    }

    unauthorized = {
        '401': _ok('UnauthorizedErrorResponse', 'Clave de API no válida o ausente'),
    }
    not_found = {
        '404': _ok(
            'SimpleErrorResponse',
            'Recurso no encontrado o app Comercios desactivada para la compañía',
        ),
    }
    val_400 = {
        '400': _one_of(
            ['ValidationErrorResponse', 'MessageErrorResponse'],
            'JSON no válido, error de validación o regla de negocio',
        ),
    }
    admin_security = [{'adminBearer': []}]
    merchant_query = [_ADMIN_MERCHANT_ID_QUERY]
    dashboard_date_query = [
        {
            'name': 'date_from',
            'in': 'query',
            'required': False,
            'description': (
                'Inicio del periodo (YYYY-MM-DD). Debe enviarse junto con '
                '`date_to`. Si se omiten ambas, el periodo es el mes en curso.'
            ),
            'schema': {'type': 'string', 'format': 'date'},
        },
        {
            'name': 'date_to',
            'in': 'query',
            'required': False,
            'description': (
                'Fin del periodo inclusive (YYYY-MM-DD). El rango máximo es 366 días.'
            ),
            'schema': {'type': 'string', 'format': 'date'},
        },
    ]
    store_state_enum = [key for key, _label in bridge_constants.STORE_STATE_VALID_CHOICES]
    product_id = _admin_path_id('product_id')
    order_id = _admin_path_id('order_id')
    attribute_id = _admin_path_id('attribute_id')
    variant_id = _admin_path_id('variant_id')

    paths: dict[str, Any] = {
        '/api/merchant_store/admin/login': {
            'post': {
                'summary': 'Iniciar sesión de responsable de comercio',
                'description': (
                    'Autentica una cuenta API de comercio con usuario y contraseña. '
                    'Devuelve una clave Bearer de alcance `merchant_store_admin`. '
                    'Personal interno, portal o credenciales inválidas: 401.'
                ),
                'operationId': 'merchant_store_admin_login',
                'requestBody': _admin_json_body('AdminLoginBody'),
                'responses': {
                    '200': _ok('AdminLoginResponse'),
                    **val_400,
                    '401': _ok(
                        'UnauthorizedErrorResponse',
                        'Usuario o contraseña no válidos',
                    ),
                    **not_found,
                },
            },
        },
        '/api/merchant_store/admin/merchants': {
            'get': {
                'summary': 'Listar comercios asignados',
                'description': (
                    'Devuelve los comercios asignados a la cuenta, incluidos los '
                    'deshabilitados. Una cuenta sin comercios recibe una lista vacía.'
                ),
                'operationId': 'merchant_store_admin_merchants_list',
                'security': admin_security,
                'responses': {
                    '200': _ok('AdminMerchantsResponse'),
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/admin/products': {
            'get': {
                'summary': 'Listar productos del comercio (incluye desactivados)',
                'operationId': 'merchant_store_admin_products_list',
                'security': admin_security,
                'parameters': [
                    *merchant_query,
                    {
                        'name': 'limit',
                        'in': 'query',
                        'required': False,
                        'schema': {
                            'type': 'integer',
                            'minimum': 1,
                            'maximum': 200,
                            'default': 80,
                        },
                    },
                    {
                        'name': 'offset',
                        'in': 'query',
                        'required': False,
                        'schema': {'type': 'integer', 'minimum': 0, 'default': 0},
                    },
                    {
                        'name': 'search',
                        'in': 'query',
                        'required': False,
                        'description': (
                            'Búsqueda por nombre de producto '
                            '(coincidencia parcial, sin distinción de mayúsculas)'
                        ),
                        'schema': {'type': 'string'},
                    },
                ],
                'responses': {
                    '200': _ok('AdminProductsPageResponse'),
                    **val_400,
                    **unauthorized,
                    **not_found,
                },
            },
            'post': {
                'summary': 'Crear producto del comercio',
                'operationId': 'merchant_store_admin_products_create',
                'security': admin_security,
                'requestBody': _admin_json_body('AdminProductCreateBody'),
                'responses': {
                    '201': _ok('AdminProductResponse', 'Producto creado'),
                    **val_400,
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/admin/products/{product_id}': {
            'get': {
                'summary': 'Detalle de producto con líneas de atributo y variantes',
                'operationId': 'merchant_store_admin_product_detail',
                'security': admin_security,
                'parameters': [product_id, *merchant_query],
                'responses': {
                    '200': _ok('AdminProductDetailResponse'),
                    **val_400,
                    **unauthorized,
                    **not_found,
                },
            },
            'patch': {
                'summary': 'Editar producto del comercio',
                'description': (
                    '`merchant_id` de consulta resuelve el comercio actual. '
                    'El cuerpo puede incluir otro `merchant_id` asignado para reasignar el producto.'
                ),
                'operationId': 'merchant_store_admin_product_patch',
                'security': admin_security,
                'parameters': [product_id, *merchant_query],
                'requestBody': _admin_json_body('AdminProductPatchBody'),
                'responses': {
                    '200': _ok('AdminProductResponse'),
                    **val_400,
                    **unauthorized,
                    **not_found,
                },
            },
            'delete': {
                'summary': 'Eliminar producto del comercio',
                'description': (
                    'Hace `unlink`. Si el producto ya se usó en pedidos, se rechaza; '
                    'desactivar (`active=false`) sigue disponible.'
                ),
                'operationId': 'merchant_store_admin_product_delete',
                'security': admin_security,
                'parameters': [product_id, *merchant_query],
                'responses': {
                    '200': _ok('AdminProductDeletedResponse'),
                    **val_400,
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/admin/uoms': {
            'get': {
                'summary': 'Listar unidades de medida',
                'operationId': 'merchant_store_admin_uoms_list',
                'security': admin_security,
                'responses': {
                    '200': _ok('AdminUomsResponse'),
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/admin/currencies': {
            'get': {
                'summary': 'Listar monedas activas',
                'operationId': 'merchant_store_admin_currencies_list',
                'security': admin_security,
                'responses': {
                    '200': _ok('AdminCurrenciesResponse'),
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/admin/taxes': {
            'get': {
                'summary': 'Listar impuestos de venta de la compañía',
                'operationId': 'merchant_store_admin_taxes_list',
                'security': admin_security,
                'responses': {
                    '200': _ok('AdminTaxesResponse'),
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/admin/attributes': {
            'get': {
                'summary': 'Listar atributos que generan variantes',
                'operationId': 'merchant_store_admin_attributes_list',
                'security': admin_security,
                'parameters': merchant_query,
                'responses': {
                    '200': _ok('AdminAttributesResponse'),
                    **val_400,
                    **unauthorized,
                    **not_found,
                },
            },
            'post': {
                'summary': 'Crear atributo de variante',
                'operationId': 'merchant_store_admin_attributes_create',
                'security': admin_security,
                'parameters': merchant_query,
                'requestBody': _admin_json_body('AdminAttributeCreateBody'),
                'responses': {
                    '201': _ok('AdminAttributeRow', 'Atributo creado'),
                    **val_400,
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/admin/attributes/{attribute_id}/values': {
            'post': {
                'summary': 'Crear valor de atributo',
                'operationId': 'merchant_store_admin_attribute_values_create',
                'security': admin_security,
                'parameters': [attribute_id, *merchant_query],
                'requestBody': _admin_json_body('AdminAttributeValueCreateBody'),
                'responses': {
                    '201': _ok('AdminAttributeValueRow', 'Valor creado'),
                    **val_400,
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/admin/products/{product_id}/attributes': {
            'put': {
                'summary': 'Sustituir las líneas de atributo del producto',
                'description': (
                    'Odoo regenera las variantes. Los extras de precio se vuelven a '
                    'poner después con `PATCH .../attribute-values`.'
                ),
                'operationId': 'merchant_store_admin_product_attributes_put',
                'security': admin_security,
                'parameters': [product_id, *merchant_query],
                'requestBody': _admin_json_body('AdminProductAttributesBody'),
                'responses': {
                    '200': _ok('AdminProductDetailResponse'),
                    **val_400,
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/admin/products/{product_id}/variants': {
            'get': {
                'summary': 'Listar variantes del producto (incluye archivadas)',
                'operationId': 'merchant_store_admin_product_variants_list',
                'security': admin_security,
                'parameters': [product_id, *merchant_query],
                'responses': {
                    '200': _ok('AdminVariantsResponse'),
                    **val_400,
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/admin/products/{product_id}/variants/{variant_id}': {
            'patch': {
                'summary': 'Editar imagen de una variante',
                'operationId': 'merchant_store_admin_product_variant_patch',
                'security': admin_security,
                'parameters': [product_id, variant_id, *merchant_query],
                'requestBody': _admin_json_body('AdminVariantPatchBody'),
                'responses': {
                    '200': _ok('AdminVariantResponse'),
                    **val_400,
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/admin/products/{product_id}/attribute-values': {
            'patch': {
                'summary': 'Actualizar el extra de precio de valores de atributo',
                'operationId': 'merchant_store_admin_product_attribute_values_patch',
                'security': admin_security,
                'parameters': [product_id, *merchant_query],
                'requestBody': _admin_json_body('AdminProductAttributeValuesPatchBody'),
                'responses': {
                    '200': _ok('AdminProductDetailResponse'),
                    **val_400,
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/admin/dashboard': {
            'get': {
                'summary': 'Resumen de estadísticas del comercio',
                'description': (
                    'KPIs del periodo: productos del catálogo, pedidos por estado, '
                    'pendientes actuales, ingresos y ticket medio por moneda, '
                    'comparación con el periodo anterior y top de productos. '
                    'Sin `date_from`/`date_to` usa el mes en curso en la zona '
                    'horaria de la compañía. No incluye datos del cliente.'
                ),
                'operationId': 'merchant_store_admin_dashboard',
                'security': admin_security,
                'parameters': [*merchant_query, *dashboard_date_query],
                'responses': {
                    '200': _ok('AdminDashboardResponse'),
                    **val_400,
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/admin/dashboard/orders-timeseries': {
            'get': {
                'summary': 'Serie diaria de pedidos del comercio',
                'description': (
                    'Un punto por día entre `date_from` y `date_to`, con días '
                    'vacíos en cero. Cada punto incluye cantidad de pedidos e '
                    'ingresos por moneda. Sin fechas usa el mes en curso.'
                ),
                'operationId': 'merchant_store_admin_dashboard_orders_timeseries',
                'security': admin_security,
                'parameters': [*merchant_query, *dashboard_date_query],
                'responses': {
                    '200': _ok('AdminDashboardTimeseriesResponse'),
                    **val_400,
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/admin/orders': {
            'get': {
                'summary': 'Listar pedidos del comercio sin datos del cliente',
                'operationId': 'merchant_store_admin_orders_list',
                'security': admin_security,
                'parameters': [
                    *merchant_query,
                    {
                        'name': 'limit',
                        'in': 'query',
                        'required': False,
                        'schema': {
                            'type': 'integer',
                            'minimum': 1,
                            'maximum': 200,
                            'default': 50,
                        },
                    },
                    {
                        'name': 'offset',
                        'in': 'query',
                        'required': False,
                        'schema': {'type': 'integer', 'minimum': 0, 'default': 0},
                    },
                    {
                        'name': 'store_state',
                        'in': 'query',
                        'required': False,
                        'schema': {'type': 'string', 'enum': store_state_enum},
                    },
                ],
                'responses': {
                    '200': _ok('AdminOrdersPageResponse'),
                    **val_400,
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/admin/orders/{order_id}': {
            'get': {
                'summary': 'Detalle de un pedido con líneas, sin datos del cliente',
                'description': (
                    'El JSON no incluye partner, nombre, teléfono, email, '
                    'dirección, GPS ni `delivery_address` del cliente.'
                ),
                'operationId': 'merchant_store_admin_order_detail',
                'security': admin_security,
                'parameters': [order_id, *merchant_query],
                'responses': {
                    '200': _ok('AdminOrderDetailResponse'),
                    **val_400,
                    **unauthorized,
                    **not_found,
                },
            },
        },
    }

    return {
        'openapi': '3.1.0',
        'info': {
            'title': 'API de administración de Comercios',
            'version': '19.0.1.29.0',
            'description': (
                'API REST JSON para que el responsable de un comercio gestione '
                'productos, variantes, precios, consulte pedidos y vea el '
                'dashboard bajo `/api/merchant_store/admin/`. El login emite una '
                'clave Bearer de alcance `merchant_store_admin`. La compañía sale '
                'del usuario. Si Comercios está apagado, las rutas responden 404. '
                'Esta cuenta no entra a `/web`, `/json/2` ni XML-RPC. '
                'Los pedidos no incluyen datos del cliente.'
            ),
        },
        'paths': paths,
        'components': components,
        'tags': [
            {
                'name': 'merchant_store_admin',
                'description': 'API de administración de comercios',
            },
        ],
    }


def build_spec(pkg_name: str) -> dict[str, Any]:
    bodies = import_module('.bodies', package=pkg_name)
    responses = import_module('.responses', package=pkg_name)
    bridge_responses = import_module('odoo.addons.order_bridge.schemas.responses')
    bridge_constants = import_module('odoo.addons.order_bridge.utils.constant')

    models = (
        _models_from_module(bodies)
        + _models_from_module(responses)
        + [
            bridge_responses.UnauthorizedErrorResponse,
            bridge_responses.ValidationErrorResponse,
        ]
    )
    components: dict[str, Any] = {'schemas': merge_components(models)}
    components['securitySchemes'] = {
        'deviceBearer': {
            'type': 'http',
            'scheme': 'bearer',
            'description': 'Clave de dispositivo del registro de Tienda Apk (`Authorization: Bearer <device_key>`).',
        },
    }

    unauthorized = {
        '401': _ok('UnauthorizedErrorResponse', 'Clave de dispositivo no válida o ausente'),
    }
    not_found = {
        '404': _ok(
            'SimpleErrorResponse',
            'Recurso no encontrado o app Comercios desactivada para la compañía',
        ),
    }
    val_400_query = {
        '400': _ok('ValidationErrorResponse', 'Parámetros de consulta no válidos'),
    }
    val_400_checkout = {
        '400': _one_of(
            ['ValidationErrorResponse', 'SimpleErrorResponse', 'MessageErrorResponse'],
            'JSON no válido, error de validación o regla de negocio',
        ),
    }
    conflict_409 = {
        '409': _ok('SimpleErrorResponse', 'Conflicto de concurrencia al crear el checkout'),
    }
    store_state_enum = [key for key, _label in bridge_constants.STORE_STATE_VALID_CHOICES]

    paths: dict[str, Any] = {
        '/api/merchant_store/merchants': {
            'get': {
                'summary': 'Listar comerciantes activos (catálogo público)',
                'operationId': 'merchant_store_merchants_list',
                'responses': {
                    '200': _ok('MerchantsListResponse'),
                    **not_found,
                },
            },
        },
        '/api/merchant_store/merchants/{merchant_id}': {
            'get': {
                'summary': 'Detalle de un comerciante activo (catálogo público)',
                'operationId': 'merchant_store_merchant_detail',
                'parameters': [
                    {
                        'name': 'merchant_id',
                        'in': 'path',
                        'required': True,
                        'schema': {'type': 'integer'},
                    },
                ],
                'responses': {
                    '200': _ok('MerchantRow'),
                    **not_found,
                },
            },
        },
        '/api/merchant_store/messaging-prices': {
            'get': {
                'summary': 'Consultar precio de mensajería por barrio para todos los comerciantes activos',
                'operationId': 'merchant_store_messaging_prices_list',
                'security': [{'deviceBearer': []}],
                'parameters': [
                    {
                        'name': 'neighborhood_id',
                        'in': 'query',
                        'required': True,
                        'schema': {'type': 'integer', 'exclusiveMinimum': 0},
                    },
                ],
                'responses': {
                    '200': _ok('MerchantMessagingPricesResponse'),
                    **val_400_query,
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/merchants/{merchant_id}/messaging-price': {
            'get': {
                'summary': 'Consultar precio de mensajería de un comerciante para un barrio',
                'operationId': 'merchant_store_merchant_messaging_price',
                'security': [{'deviceBearer': []}],
                'parameters': [
                    {
                        'name': 'merchant_id',
                        'in': 'path',
                        'required': True,
                        'schema': {'type': 'integer'},
                    },
                    {
                        'name': 'neighborhood_id',
                        'in': 'query',
                        'required': True,
                        'schema': {'type': 'integer', 'exclusiveMinimum': 0},
                    },
                ],
                'responses': {
                    '200': _ok('MerchantMessagingPriceResponse'),
                    **val_400_query,
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/products': {
            'get': {
                'summary': 'Listado de productos de comerciantes (paginado, catálogo público)',
                'operationId': 'merchant_store_products_list',
                'parameters': [
                    {
                        'name': 'limit',
                        'in': 'query',
                        'required': False,
                        'schema': {'type': 'integer', 'minimum': 1, 'maximum': 200, 'default': 80},
                    },
                    {
                        'name': 'offset',
                        'in': 'query',
                        'required': False,
                        'schema': {'type': 'integer', 'minimum': 0, 'default': 0},
                    },
                    {
                        'name': 'merchant_id',
                        'in': 'query',
                        'required': False,
                        'schema': {'type': 'integer', 'exclusiveMinimum': 0},
                    },
                    {
                        'name': 'search',
                        'in': 'query',
                        'required': False,
                        'description': 'Búsqueda por nombre de producto (coincidencia parcial, sin distinción de mayúsculas)',
                        'schema': {'type': 'string'},
                    },
                ],
                'responses': {
                    '200': _ok('MerchantProductsPageResponse'),
                    **val_400_query,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/products/{product_id}': {
            'get': {
                'summary': 'Detalle de producto de comerciante (catálogo público)',
                'operationId': 'merchant_store_product_detail',
                'parameters': [
                    {
                        'name': 'product_id',
                        'in': 'path',
                        'required': True,
                        'schema': {'type': 'integer'},
                    },
                ],
                'responses': {
                    '200': _ok('MerchantProductDetailResponse'),
                    **not_found,
                },
            },
        },
        '/api/merchant_store/checkouts': {
            'post': {
                'summary': 'Crear checkout de comerciantes (una suborden por comerciante)',
                'description': (
                    'Crea una suborden por cada comerciante presente en `lines`. '
                    'Idempotente por `client_checkout_id`: reutilizar el mismo identificador '
                    'en reintentos devuelve las subórdenes ya creadas sin duplicarlas.'
                ),
                'operationId': 'merchant_store_checkouts_create',
                'security': [{'deviceBearer': []}],
                'requestBody': {
                    'required': True,
                    'content': {'application/json': {'schema': _ref('CheckoutCreateBody')}},
                },
                'responses': {
                    '200': _ok('CheckoutCreatedResponse'),
                    **val_400_checkout,
                    **unauthorized,
                    **not_found,
                    **conflict_409,
                },
            },
        },
        '/api/merchant_store/orders': {
            'get': {
                'summary': 'Listar subórdenes de comerciantes del cliente',
                'operationId': 'merchant_store_orders_list',
                'security': [{'deviceBearer': []}],
                'parameters': [
                    {
                        'name': 'limit',
                        'in': 'query',
                        'required': False,
                        'schema': {'type': 'integer', 'minimum': 1, 'maximum': 200, 'default': 50},
                    },
                    {
                        'name': 'offset',
                        'in': 'query',
                        'required': False,
                        'schema': {'type': 'integer', 'minimum': 0, 'default': 0},
                    },
                    {
                        'name': 'store_state',
                        'in': 'query',
                        'required': False,
                        'schema': {'type': 'string', 'enum': store_state_enum},
                    },
                ],
                'responses': {
                    '200': _ok('MerchantOrdersPageResponse'),
                    **val_400_query,
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/orders/{order_id}': {
            'get': {
                'summary': 'Detalle de una suborden con sus líneas',
                'operationId': 'merchant_store_order_detail',
                'security': [{'deviceBearer': []}],
                'parameters': [
                    {
                        'name': 'order_id',
                        'in': 'path',
                        'required': True,
                        'schema': {'type': 'integer'},
                    },
                ],
                'responses': {
                    '200': _ok('MerchantOrderDetailResponse'),
                    **unauthorized,
                    **not_found,
                },
            },
        },
        '/api/merchant_store/purchases': {
            'get': {
                'summary': 'Listar historial de órdenes del cliente (tienda y comercios)',
                'description': (
                    'Historial plano para la app: devuelve cada pedido de Tienda Apk '
                    '(`source: "store"`) y cada orden de comerciante (`source: "merchant"`) '
                    'como una fila independiente ordenada por `date_order` descendente. '
                    'Ambas variantes incluyen `order.delivery_address` con la dirección '
                    'congelada al crear el pedido.'
                ),
                'operationId': 'merchant_store_purchases_list',
                'security': [{'deviceBearer': []}],
                'parameters': [
                    {
                        'name': 'limit',
                        'in': 'query',
                        'required': False,
                        'schema': {'type': 'integer', 'minimum': 1, 'maximum': 200, 'default': 50},
                    },
                    {
                        'name': 'offset',
                        'in': 'query',
                        'required': False,
                        'schema': {'type': 'integer', 'minimum': 0, 'default': 0},
                    },
                ],
                'responses': {
                    '200': _ok('MerchantPurchasesPageResponse'),
                    **val_400_query,
                    **unauthorized,
                    **not_found,
                },
            },
        },
    }

    return {
        'openapi': '3.1.0',
        'info': {
            'title': 'API Comercios',
            'version': '19.0.1.12.0',
            'description': (
                'API REST JSON para productos y subórdenes de comerciantes externos bajo '
                '`/api/merchant_store/`. El catálogo (comerciantes y productos) es público: '
                'Bearer opcional; la compañía se resuelve como en el catálogo de Tienda Apk '
                '(`X-Company-Slug`, `company_slug`, subdominio o compañía única / del dispositivo). '
                'Checkout, precios de mensajería, órdenes y compras exigen Bearer; entonces '
                'la compañía es la del dispositivo.'
            ),
        },
        'paths': paths,
        'components': components,
        'tags': [{'name': 'merchant_store', 'description': 'API de comerciantes, catálogo y subórdenes'}],
    }


def _write_spec(root: Path, rels: tuple[str, ...], spec: dict[str, Any]) -> None:
    text = json.dumps(spec, indent=2, sort_keys=True) + '\n'
    for rel in rels:
        out = root / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding='utf-8')
        print(f'Wrote {out}')


def main() -> None:
    pkg = load_merchant_store_schemas()
    root = Path(__file__).resolve().parent.parent
    _write_spec(root, ('docs/openapi.json', 'static/openapi.json'), build_spec(pkg))
    _write_spec(
        root,
        ('docs/openapi-admin.json', 'static/openapi-admin.json'),
        build_admin_spec(pkg),
    )


if __name__ == '__main__':
    main()
