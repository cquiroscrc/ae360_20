# -*- coding: utf-8 -*-
"""Crea sucursal/caja default y reasigna secuencias fe.XX.company_id conservando number_next."""

import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    Company = env["res.company"].sudo()
    cr.execute(
        """
        SELECT EXISTS (
            SELECT 1 FROM information_schema.tables
            WHERE table_name = 'ae360_fe_mig_sucursal_terminal'
        )
        """
    )
    tiene_tabla = cr.fetchone()[0]
    numeros_por_compania = {}
    if tiene_tabla:
        cr.execute(
            "SELECT company_id, sucursal, terminal FROM ae360_fe_mig_sucursal_terminal"
        )
        numeros_por_compania = {
            company_id: (sucursal or 1, terminal or 1)
            for company_id, sucursal, terminal in cr.fetchall()
        }

    for company in Company.search([]):
        n_suc, n_caja = numeros_por_compania.get(company.id, (1, 1))
        company._l10n_cr_fe_asegurar_sucursal_caja_default(
            numero_sucursal=n_suc,
            numero_caja=n_caja,
            migrar_secuencias_legacy=True,
        )
        company._l10n_cr_fe_asegurar_secuencias_basicas()
        _logger.info(
            "ae360_fe 19.0.1.0.132: compañía %s → sucursal %s, caja %s.",
            company.name,
            n_suc,
            n_caja,
        )

    if tiene_tabla:
        cr.execute("DROP TABLE IF EXISTS ae360_fe_mig_sucursal_terminal")
    _logger.info("ae360_fe 19.0.1.0.132: sucursales, cajas y secuencias FE migradas.")
