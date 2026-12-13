# -*- coding: utf-8 -*-
"""Elimina la acción y vistas del panel Reprocesos (sustituido por Colas/Errores)."""

import logging

_logger = logging.getLogger(__name__)

_XMLIDS = (
    "ae360_fe.action_fe_reprocesos",
    "ae360_fe.view_fe_reprocesos_search",
    "ae360_fe.view_fe_reprocesos_list",
)


def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    for xmlid in _XMLIDS:
        rec = env.ref(xmlid, raise_if_not_found=False)
        if rec:
            rec.unlink()
            _logger.info("ae360_fe 19.0.1.0.130: eliminado %s", xmlid)
