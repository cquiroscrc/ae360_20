# -*- coding: utf-8 -*-
"""Familias de catálogos de códigos FE (clave técnica + nombre para mantenimiento en Odoo)."""

from odoo import fields, models


class L10nCrCatalogoFamiliaFe(models.Model):
    _name = "l10n_cr.catalogo_familia_fe"
    _description = "Familia de catálogo código FE (Hacienda CR)"
    _order = "codigo"

    codigo = fields.Char(
        string="Clave técnica",
        required=True,
        index=True,
        help="Identificador estable (p. ej. nota5_condicion_venta). No cambiar tras crear datos.",
    )
    nombre = fields.Char(
        string="Nombre",
        required=True,
        translate=False,
    )
    nota = fields.Char(
        string="Referencia normativa",
        help="Texto orientativo (p. ej. «Nota 5») para quien mantiene el catálogo.",
    )

    _sql_constraints = [
        (
            "l10n_cr_catalogo_familia_fe_codigo_unico",
            "unique(codigo)",
            "La clave técnica de la familia debe ser única.",
        ),
    ]
