# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, api
from odoo.addons.ae360_fe.hooks import (
    corregir_menus_raiz_abrian_instalador,
    renombrar_entrada_raiz_settings,
)


def migrate(cr, version):
    """Menú app como carpeta + entrada Dashboard hija; reaplica corrección."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    renombrar_entrada_raiz_settings(env)
    corregir_menus_raiz_abrian_instalador(env)
