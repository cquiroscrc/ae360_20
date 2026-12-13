# -*- coding: utf-8 -*-
"""Compatibilidad Odoo 20: API antigua get_param / set_param."""

from odoo import api, models


class IrConfigParameter(models.Model):
    _inherit = "ir.config_parameter"

    @api.model
    def get_param(self, key, default=False):
        value = self.get_str(key, default if isinstance(default, str) else "")
        if value in (None, "") and default is not False:
            return default
        if value in (None, "") and default is False:
            return False
        return value

    @api.model
    def set_param(self, key, value):
        if value is False or value is None:
            self.set_str(key, "")
        else:
            self.set_str(key, str(value))