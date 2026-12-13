# -*- coding: utf-8 -*-
"""Reasegura consecutivos FE por compañía tras actualización."""

import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    from odoo.addons.ae360_fe.hooks import asegurar_secuencias_fe_companias

    asegurar_secuencias_fe_companias(env)
    _logger.info("ae360_fe 19.0.1.0.120: secuencias FE verificadas por compañía.")
