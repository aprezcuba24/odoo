# Part of Odoo. See LICENSE file for full copyright and licensing details.

from .hooks import post_init_hook, uninstall_hook  # noqa: F401  # manifest hooks

from . import controllers
from . import models
from . import wizards
