# -*- coding: utf-8 -*-
"""Asegura consecutivos FE por compañía y parámetros de catálogo al actualizar."""

import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    from odoo.addons.ae360_fe.hooks import (
        asegurar_parametros_ubicacion_cr_si_faltan,
        asegurar_secuencias_fe_companias,
    )

    asegurar_parametros_ubicacion_cr_si_faltan(env)
    asegurar_secuencias_fe_companias(env)
    _logger.info("ae360_fe 19.0.1.0.119: secuencias FE y parámetros de catálogo verificados.")
