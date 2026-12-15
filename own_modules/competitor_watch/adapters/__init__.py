# Part of Odoo. See LICENSE file for full copyright and licensing details.

from . import elyerro
from . import fixture
from .registry import ADAPTERS, get_adapter, register_adapter

__all__ = ['ADAPTERS', 'get_adapter', 'register_adapter']
