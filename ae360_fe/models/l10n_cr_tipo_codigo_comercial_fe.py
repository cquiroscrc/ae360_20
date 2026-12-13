# -*- coding: utf-8 -*-
"""Catálogo Nota 12 — «Tipo» en «CodigoComercial» / «TipoSurtido» en surtido."""

import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_PATRON = re.compile(r"^[0-9]{2}$")


class L10nCrTipoCodigoComercialFe(models.Model):
    _name = "l10n_cr.tipo_codigo_comercial_fe"
    _description = "Tipo código comercial FE (Nota 12 Hacienda CR)"
    _order = "secuencia, codigo"

    codigo = fields.Char(
        string="Código",
        required=True,
        index=True,
        help="Dos dígitos según Nota 12 (campo «Tipo» o «TipoSurtido» en el XML).",
    )
    descripcion = fields.Char(string="Descripción", required=True, translate=False)
    secuencia = fields.Integer(string="Secuencia", default=10)
    activo = fields.Boolean(string="Activo", default=True)

    _sql_constraints = [
        ("l10n_cr_tipo_codigo_comercial_fe_codigo_unico", "unique(codigo)", "El código de tipo debe ser único."),
    ]

    def name_get(self):
        return [(rec.id, f"{rec.codigo} – {rec.descripcion}") for rec in self]

    @api.constrains("codigo")
    def _validar_codigo(self):
        for registro in self:
            c = (registro.codigo or "").strip()
            if not _PATRON.match(c):
                raise ValidationError(
                    _("El código «%(cod)s» debe ser exactamente dos dígitos (Nota 12).") % {"cod": registro.codigo}
                )
