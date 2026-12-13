# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, api

from odoo.addons.ae360_fe.hooks import eliminar_vistas_fe_en_formulario_compania


def migrate(cr, version):
    """Elimina vistas FE en res.company (solo panel AE360 FE)."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    eliminar_vistas_fe_en_formulario_compania(env)
