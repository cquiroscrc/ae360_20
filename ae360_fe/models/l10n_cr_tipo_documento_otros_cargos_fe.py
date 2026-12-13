# -*- coding: utf-8 -*-
"""Catálogo Nota 16 — Tipo de documento otros cargos («TipoDocumentoOC») Hacienda CR v4.4."""

import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_PATRON_CODIGO_NOTA16 = re.compile(r"^[0-9]{2}$")


class L10nCrTipoDocumentoOtrosCargosFe(models.Model):
    _name = "l10n_cr.tipo_documento_otros_cargos_fe"
    _description = "Tipo de documento otros cargos FE (Nota 16 Hacienda CR)"
    _order = "codigo"
    _rec_name = "descripcion"

    codigo = fields.Char(
        string="Código",
        required=True,
        index=True,
        help="Dos dígitos según Nota 16 (Hacienda CR). Debe coincidir con «TipoDocumentoOC» en el XML.",
    )
    descripcion = fields.Char(
        string="Descripción",
        required=True,
        translate=False,
    )
    activo = fields.Boolean(
        string="Activo",
        default=True,
        help="Si está desactivado, el código no se considera válido en la validación XML con contexto Odoo.",
    )

    _sql_constraints = [
        (
            "l10n_cr_tipo_documento_oc_fe_codigo_unico",
            "unique(codigo)",
            "El código de tipo de documento otros cargos debe ser único.",
        ),
    ]

    def name_get(self):
        return [(rec.id, f"{rec.codigo} – {rec.descripcion}") for rec in self]

    @api.constrains("codigo")
    def _validar_formato_codigo(self):
        for registro in self:
            codigo = (registro.codigo or "").strip()
            if not _PATRON_CODIGO_NOTA16.match(codigo):
                raise ValidationError(
                    _("El código «%(cod)s» debe ser exactamente dos dígitos (Nota 16).")
                    % {"cod": registro.codigo}
                )
