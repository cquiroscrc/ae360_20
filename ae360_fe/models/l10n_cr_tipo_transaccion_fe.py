# -*- coding: utf-8 -*-
"""Catálogo Nota 22 — Tipo de transacción (campo «TipoTransaccion») Hacienda CR v4.4."""

import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_PATRON_CODIGO_NOTA22 = re.compile(r"^[0-9]{2}$")


class L10nCrTipoTransaccionFe(models.Model):
    _name = "l10n_cr.tipo_transaccion_fe"
    _description = "Tipo de transacción FE (Nota 22 Hacienda CR)"
    _order = "codigo"
    _rec_name = "descripcion"

    codigo = fields.Char(
        string="Código",
        required=True,
        index=True,
        help="Dos dígitos según Nota 22 (Hacienda CR). Debe coincidir con el valor enviado en «TipoTransaccion» del XML.",
    )
    descripcion = fields.Char(
        string="Descripción",
        required=True,
        translate=False,
    )
    activo = fields.Boolean(
        string="Activo",
        default=True,
        help="Si está desactivado, el código no aparecerá en el desplegable de facturas (salvo respaldo interno).",
    )

    _sql_constraints = [
        (
            "l10n_cr_tipo_transaccion_fe_codigo_unico",
            "unique(codigo)",
            "El código de tipo de transacción debe ser único.",
        ),
    ]

    def name_get(self):
        return [(rec.id, f"{rec.codigo} – {rec.descripcion}") for rec in self]

    @api.constrains("codigo")
    def _validar_formato_codigo(self):
        for registro in self:
            codigo = (registro.codigo or "").strip()
            if not _PATRON_CODIGO_NOTA22.match(codigo):
                raise ValidationError(
                    _(
                        "El código «%(cod)s» debe ser exactamente dos dígitos (Nota 22)."
                    )
                    % {"cod": registro.codigo}
                )
