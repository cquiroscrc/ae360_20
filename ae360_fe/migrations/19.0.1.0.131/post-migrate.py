# -*- coding: utf-8 -*-
"""Rellena la URL oficial de correspondencia CIIU si el parámetro quedó vacío."""

import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    from odoo.addons.ae360_fe.hooks import asegurar_parametros_ubicacion_cr_si_faltan

    asegurar_parametros_ubicacion_cr_si_faltan(env)
    _logger.info("ae360_fe 19.0.1.0.131: parámetros de catálogo (CIIU/CABYS/ubicaciones) verificados.")
