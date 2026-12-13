# -*- coding: utf-8 -*-
"""Datos de contacto y ubicación para FE Costa Rica."""

from odoo import _, api, fields, models

from .l10n_cr_ubicacion import (
    codigo_xml_canton_cr,
    codigo_xml_distrito_cr,
    codigo_xml_provincia_cr,
)

_TIPO_IDENTIFICACION_CONSUMIDOR_FINAL_CR = "06"


_L10N_CR_UBICACION_M2O_FIELDS_PARTNER = frozenset(
    {
        "l10n_cr_ubicacion_provincia_id",
        "l10n_cr_ubicacion_canton_id",
        "l10n_cr_ubicacion_distrito_id",
        "l10n_cr_barrio_id",
    }
)


class ResPartner(models.Model):
    _inherit = "res.partner"

    def write(self, vals):
        vals = dict(vals)
        if "l10n_cr_provincia" in vals and vals["l10n_cr_provincia"] not in (False, None, ""):
            vals["l10n_cr_provincia"] = codigo_xml_provincia_cr(vals.get("l10n_cr_provincia"))
        if "l10n_cr_canton" in vals and vals["l10n_cr_canton"] not in (False, None, ""):
            vals["l10n_cr_canton"] = codigo_xml_canton_cr(vals.get("l10n_cr_canton"))
        if "l10n_cr_distrito" in vals and vals["l10n_cr_distrito"] not in (False, None, ""):
            vals["l10n_cr_distrito"] = codigo_xml_distrito_cr(vals.get("l10n_cr_distrito"))
        res = super().write(vals)
        if self.env.context.get("ae360_skip_sync_l10n_cr_codigos_xml"):
            return res
        if _L10N_CR_UBICACION_M2O_FIELDS_PARTNER.intersection(vals):
            for partner in self:
                partner.with_context(ae360_skip_sync_l10n_cr_codigos_xml=True)._sync_l10n_cr_codigos_xml_desde_ubicacion_catalogo()
        return res

    def _sync_l10n_cr_codigos_xml_desde_ubicacion_catalogo(self):
        """Códigos territoriales del XML del receptor desde el catálogo M2o."""
        for partner in self:
            provincia = partner.l10n_cr_ubicacion_provincia_id
            canton = partner.l10n_cr_ubicacion_canton_id
            distrito = partner.l10n_cr_ubicacion_distrito_id
            barrio = partner.l10n_cr_barrio_id
            partner.with_context(ae360_skip_sync_l10n_cr_codigos_xml=True).write(
                {
                    "l10n_cr_provincia": codigo_xml_provincia_cr(
                        provincia.codigo if provincia else ""
                    )
                    if provincia
                    else partner.l10n_cr_provincia,
                    "l10n_cr_canton": codigo_xml_canton_cr(
                        canton.codigo if canton else partner.l10n_cr_canton or "01"
                    ),
                    "l10n_cr_distrito": codigo_xml_distrito_cr(
                        distrito.codigo if distrito else partner.l10n_cr_distrito or "01"
                    ),
                    "l10n_cr_barrio": (barrio.codigo or "").strip() if barrio else partner.l10n_cr_barrio,
                }
            )

    @api.model
    def _selection_l10n_cr_cedula_tipo(self):
        return self.env["l10n_cr.codigo_catalogo_fe"].tuplas_selection_por_clave_familia(
            "tipo_identificacion_cr"
        )

    l10n_cr_cedula_tipo = fields.Selection(
        selection="_selection_l10n_cr_cedula_tipo",
        string="Tipo de identificación CR",
        default="02",
        help="Catálogo en Odoo: «Códigos catálogo FE» → familia tipo_identificacion_cr.",
    )
    l10n_cr_actividad_id = fields.Many2one(
        "l10n_cr.ciiu.correspondencia",
        string="Actividad económica (catálogo)",
        domain="[('active', '=', True)]",
    )
    l10n_cr_actividad = fields.Char(
        string="Código CIIU 4 (FE)",
        compute="_compute_l10n_cr_actividad_codigo",
        inverse="_inverse_l10n_cr_actividad_codigo",
        store=True,
        help="Requerido en v4.4 cuando el receptor es empresa.",
    )
    l10n_cr_ciiu_codigo_atv = fields.Char(
        related="l10n_cr_actividad_id.codigo_atv",
        string="Código ATV (CIIU3)",
        readonly=True,
    )
    l10n_cr_ciiu_nombre_atv = fields.Char(
        related="l10n_cr_actividad_id.nombre_atv",
        string="Nombre ATV",
        readonly=True,
    )
    l10n_cr_ciiu_codigo_subclase = fields.Char(
        related="l10n_cr_actividad_id.codigo_subclase_tribu",
        string="Subclase TRIBU-CR",
        readonly=True,
    )
    l10n_cr_ciiu_nombre_subclase = fields.Char(
        related="l10n_cr_actividad_id.nombre_subclase_tribu",
        string="Nombre subclase TRIBU-CR",
        readonly=True,
    )
    l10n_cr_ciiu_especialidad = fields.Char(
        related="l10n_cr_actividad_id.especialidad_tribu",
        string="Especialidad TRIBU-CR",
        readonly=True,
    )

    @api.depends("l10n_cr_actividad_id", "l10n_cr_actividad_id.codigo_ciiu4")
    def _compute_l10n_cr_actividad_codigo(self):
        for contacto in self:
            contacto.l10n_cr_actividad = (
                contacto.l10n_cr_actividad_id.codigo_ciiu4 or ""
            )

    def _inverse_l10n_cr_actividad_codigo(self):
        Catalogo = self.env["l10n_cr.ciiu.correspondencia"]
        for contacto in self:
            codigo = (contacto.l10n_cr_actividad or "").strip()
            if not codigo:
                contacto.l10n_cr_actividad_id = False
                continue
            contacto.l10n_cr_actividad_id = Catalogo.search(
                [("codigo_ciiu4", "=", codigo)], limit=1
            )

    l10n_cr_acepta_doc_electronico = fields.Boolean(
        string="Acepta documento electrónico",
        default=True,
    )
    l10n_cr_emite_doc_electronico = fields.Boolean(
        string="Emite documento electrónico",
        default=False,
    )
    l10n_cr_provincia = fields.Char(string="Código provincia")
    l10n_cr_canton = fields.Char(string="Código cantón")
    l10n_cr_distrito = fields.Char(string="Código distrito")
    l10n_cr_barrio = fields.Char(string="Código barrio")

    l10n_cr_ubicacion_provincia_id = fields.Many2one(
        "l10n_cr.ubicacion.provincia",
        string="Provincia (catálogo)",
    )
    l10n_cr_ubicacion_canton_id = fields.Many2one(
        "l10n_cr.ubicacion.canton",
        string="Cantón (catálogo)",
    )
    l10n_cr_ubicacion_distrito_id = fields.Many2one(
        "l10n_cr.ubicacion.distrito",
        string="Distrito (catálogo)",
    )
    l10n_cr_barrio_id = fields.Many2one(
        "l10n_cr.ubicacion.barrio",
        string="Barrio (catálogo)",
    )

    def l10n_cr_fe_es_consumidor_final(self):
        """True si el contacto es «No contribuyente» (catálogo 06) — candidato a Tiquete Electrónico."""
        self.ensure_one()
        return (self.l10n_cr_cedula_tipo or "").strip() == _TIPO_IDENTIFICACION_CONSUMIDOR_FINAL_CR

    @api.model
    def l10n_cr_fe_resolver_tipo_comprobante_venta(self, move_type, partner, tiene_nota_debito=False):
        """Resuelve 01/02/03/04 para ventas (account.move y futuro POS).

        - ``06`` en el receptor → Tiquete (04).
        - Contribuyente con identificación → Factura (01) o ND (02).
        """
        if move_type == "out_refund":
            return "03"
        if move_type == "out_invoice":
            if tiene_nota_debito:
                return "02"
            receptor = partner.commercial_partner_id if partner else self.env["res.partner"]
            if receptor and receptor.l10n_cr_fe_es_consumidor_final():
                return "04"
            return "01"
        return ""

    @api.model
    def l10n_cr_fe_get_consumidor_final(self):
        """Contacto «Consumidor final» (xmlid o búsqueda por nombre + tipo 06)."""
        contacto = self.env.ref(
            "ae360_fe.partner_consumidor_final_cr",
            raise_if_not_found=False,
        )
        if contacto and contacto.exists():
            return contacto
        return self.search(
            [
                ("l10n_cr_cedula_tipo", "=", _TIPO_IDENTIFICACION_CONSUMIDOR_FINAL_CR),
                ("name", "=ilike", "Consumidor final"),
            ],
            limit=1,
        )

    def action_fe_rellenar_m2o_ubicacion_y_pais_cr(self):
        self.ensure_one()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Ubicación"),
                "message": _(
                    "El rellenado automático desde códigos no está implementado en esta rama del módulo."
                ),
                "type": "info",
            },
        }
