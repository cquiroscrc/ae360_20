# -*- coding: utf-8 -*-
"""Líneas de catálogo: códigos y descripciones por familia (sin listas fijas en Python)."""

from odoo import api, fields, models


class L10nCrCodigoCatalogoFe(models.Model):
    _name = "l10n_cr.codigo_catalogo_fe"
    _description = "Código catálogo FE (Hacienda CR)"
    _order = "familia_id, sequence, codigo"

    familia_id = fields.Many2one(
        "l10n_cr.catalogo_familia_fe",
        string="Familia de catálogo",
        required=True,
        ondelete="cascade",
        index=True,
    )
    codigo = fields.Char(string="Código", required=True, index=True)
    descripcion = fields.Char(string="Descripción", required=True, translate=False)
    activo = fields.Boolean(string="Activo", default=True)
    sequence = fields.Integer(string="Secuencia", default=10)

    _sql_constraints = [
        (
            "l10n_cr_codigo_catalogo_fe_familia_codigo_unico",
            "unique(familia_id, codigo)",
            "El código debe ser único dentro de cada familia.",
        ),
    ]

    def name_get(self):
        return [(rec.id, f"{rec.codigo} – {rec.descripcion}") for rec in self]

    @api.model
    def tuplas_selection_por_clave_familia(self, clave_familia):
        """Tuplas (valor, etiqueta) para campos Selection enlazados a esta familia (solo BD)."""
        Familia = self.env["l10n_cr.catalogo_familia_fe"]
        familia = Familia.search([("codigo", "=", clave_familia)], limit=1)
        if not familia:
            return []
        filas = self.search(
            [("familia_id", "=", familia.id), ("activo", "=", True)],
            order="sequence, codigo",
        )
        return [(fila.codigo, f"{fila.codigo} – {fila.descripcion}") for fila in filas]

    @api.model
    def descripcion_por_clave_familia_y_codigo(self, clave_familia, codigo, texto_defecto=""):
        """Descripción de un código activo (p. ej. etiqueta de secuencia FE)."""
        codigo_limpio = (codigo or "").strip()
        if not codigo_limpio:
            return texto_defecto
        familia = self.env["l10n_cr.catalogo_familia_fe"].search(
            [("codigo", "=", clave_familia)], limit=1
        )
        if not familia:
            return texto_defecto or codigo_limpio
        fila = self.search(
            [
                ("familia_id", "=", familia.id),
                ("codigo", "=", codigo_limpio),
                ("activo", "=", True),
            ],
            limit=1,
        )
        return (fila.descripcion or texto_defecto or codigo_limpio) if fila else (texto_defecto or codigo_limpio)

    @api.model
    def opciones_panel_por_clave_familia(self, clave_familia):
        """Lista {codigo, etiqueta} para selects OWL del panel FE."""
        return [
            {"codigo": codigo, "etiqueta": etiqueta}
            for codigo, etiqueta in self.tuplas_selection_por_clave_familia(clave_familia)
        ]
