# Part of Odoo. See LICENSE file for full copyright and licensing details.

ADAPTERS = {}


def register_adapter(adapter_cls):
    """Register an adapter class by its ``code``. Returns the class."""
    code = (getattr(adapter_cls, 'code', None) or '').strip()
    if not code:
        raise ValueError('Adapter code cannot be empty.')
    ADAPTERS[code] = adapter_cls
    return adapter_cls


def get_adapter(code):
    """Return an adapter instance for ``code``, or None if unknown."""
    adapter_cls = ADAPTERS.get((code or '').strip())
    if adapter_cls is None:
        return None
    return adapter_cls()
