# -*- coding: utf-8 -*-
"""Guarda sucursal/terminal enteros antes de convertirlos a related de sucursal/caja."""

import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    cr.execute(
        """
        CREATE TABLE IF NOT EXISTS ae360_fe_mig_sucursal_terminal (
            company_id integer PRIMARY KEY,
            sucursal integer,
            terminal integer
        )
        """
    )
    cr.execute(
        """
        INSERT INTO ae360_fe_mig_sucursal_terminal (company_id, sucursal, terminal)
        SELECT
            id,
            COALESCE(l10n_cr_fe_sucursal, 1),
            COALESCE(l10n_cr_fe_terminal, 1)
        FROM res_company
        ON CONFLICT (company_id) DO NOTHING
        """
    )
    cr.execute("SELECT COUNT(*) FROM ae360_fe_mig_sucursal_terminal")
    total = cr.fetchone()[0]
    _logger.info(
        "ae360_fe 19.0.1.0.132: guardados sucursal/terminal de %s compañías para migrar.",
        total,
    )
