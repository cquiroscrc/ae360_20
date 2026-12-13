# -*- coding: utf-8 -*-
"""Catálogo Nota 15 — unidades de medida admitidas en «UnidadMedida*» (subset RTC / Hacienda CR v4.4)."""

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_LONGITUD_MAX_CODIGO = 15


class L10nCrUnidadMedidaFe(models.Model):
    _name = "l10n_cr.unidad_medida_fe"
    _description = "Unidad de medida FE (Nota 15 Hacienda CR)"
    _order = "secuencia, codigo"

    codigo = fields.Char(
        string="Código",
        required=True,
        index=True,
        help="Valor exacto enviado en «UnidadMedida», «UnidadMedidaSurtido», etc. (máximo 15 caracteres; anexo / XSD).",
    )
    descripcion = fields.Char(string="Descripción", required=True, translate=False)
    secuencia = fields.Integer(string="Secuencia", default=10)
    activo = fields.Boolean(string="Activo", default=True)

    _sql_constraints = [
        ("l10n_cr_unidad_medida_fe_codigo_unico", "unique(codigo)", "El código de unidad debe ser único."),
    ]

    def name_get(self):
        return [(rec.id, f"{rec.codigo} – {rec.descripcion}") for rec in self]

    @api.constrains("codigo")
    def _validar_codigo(self):
        for registro in self:
            c = (registro.codigo or "").strip()
            if not c:
                raise ValidationError(_("El código de unidad es obligatorio."))
            if len(c) > _LONGITUD_MAX_CODIGO:
                raise ValidationError(
                    _("El código no puede superar %(n)s caracteres.") % {"n": _LONGITUD_MAX_CODIGO}
                )
