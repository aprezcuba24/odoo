# Part of Odoo. See LICENSE file for full copyright and licensing details.

"""Adapter contract for competitor catalog fetches.

Adapters are plain Python classes (not Odoo models). The core persists
``required_metadata_keys`` and passes site metadata through without
interpreting keys. Fetch method (HTML vs public API) is adapter-specific.
"""


class AdapterError(Exception):
    """Raised when an adapter cannot produce a valid offer list."""


class BaseAdapter:
    """Contract: declare metadata keys and return normalized offers."""

    code = ''
    label = ''
    required_metadata_keys = ()
    # HTML shown in the site form when this adapter is selected.
    setup_help = ''

    def fetch_offers(self, site):
        """Return a list of offer dicts for ``site``.

        Each offer must include:
        - ``name`` (str, non-empty)
        - ``price`` (number >= 0)
        - ``currency`` (str, non-empty ISO-like code)
        - ``external_id`` (str, non-empty, unique within the list)
        - ``url`` (str, optional)
        - ``barcode`` (str, optional)
        - ``category_external_id`` (str, optional)
        - ``category_name`` (str, optional)
        """
        raise NotImplementedError
