# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""Compatibilidad temporal para clientes con versión <= 1.0.15.

NOTA DE ELIMINACIÓN:
Los clientes (APK y web) hasta la versión 1.0.15 no soportan productos con
variantes agrupadas (``has_variants`` / ``attributes`` / ``variants``) y
esperan recibir cada variante como un producto independiente.

Cuando ya no queden clientes en producción con ``X-App-Version <= 1.0.15``:
1. Eliminar este archivo (``client_version.py``).
2. Eliminar las ramas ``client_uses_legacy_flat_variants`` en:
   - ``own_modules/order_bridge/controllers/catalog.py``
   - ``own_modules/merchant_store/controllers/products.py``
3. Eliminar los tests de compatibilidad legada en:
   - ``own_modules/order_bridge/tests/test_product_variants.py``
   - ``own_modules/merchant_store/tests/test_merchant_variants.py``
"""

import re

LEGACY_FLAT_VARIANTS_MAX_VERSION = (1, 0, 15)

_SEMVER_RE = re.compile(r'(\d+)\.(\d+)(?:\.(\d+))?')


def parse_app_version(app_version):
    """Extract the first ``(major, minor, patch)`` tuple from ``X-App-Version``.

    Accepts values like ``'1.0.15'``, ``'1.0.15 apk'``, ``'1.0.0 web'``,
    or ``'1.0'`` (missing patch defaults to ``0``). Returns ``None`` when
    missing or unparseable.
    """
    if app_version is None:
        return None
    match = _SEMVER_RE.search(str(app_version))
    if not match:
        return None
    major = int(match.group(1))
    minor = int(match.group(2))
    patch = int(match.group(3)) if match.group(3) is not None else 0
    return (major, minor, patch)


def client_uses_legacy_flat_variants(app_version):
    """Return True if ``X-App-Version`` is ``<= 1.0.15`` (flat variants mode).

    Missing or unparseable headers default to ``False`` (grouped variants).
    """
    parsed = parse_app_version(app_version)
    if parsed is None:
        return False
    return parsed <= LEGACY_FLAT_VARIANTS_MAX_VERSION
