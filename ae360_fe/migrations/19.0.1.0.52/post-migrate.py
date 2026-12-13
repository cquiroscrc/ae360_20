# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, api

from odoo.addons.ae360_fe.hooks import eliminar_config_fe_ajustes_ae360_y_accion_antigua


def migrate(cr, version):
    """Quita la vista que metía FE en Ajustes → AE360 y la acción antigua de ajustes."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    eliminar_config_fe_ajustes_ae360_y_accion_antigua(env)
