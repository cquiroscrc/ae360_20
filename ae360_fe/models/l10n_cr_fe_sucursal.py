# -*- coding: utf-8 -*-
"""Sucursales y cajas Hacienda (parte del consecutivo de 20 dígitos)."""

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class L10nCrFeSucursal(models.Model):
    _name = "l10n_cr.fe.sucursal"
    _description = "Sucursal FE Hacienda CR"
    _order = "company_id, numero, id"

    name = fields.Char(string="Nombre", required=True)
    numero = fields.Integer(
        string="Número Hacienda",
        required=True,
        default=1,
        help="Posiciones 1-3 del consecutivo (001-999).",
    )
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Compañía",
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    caja_ids = fields.One2many(
        comodel_name="l10n_cr.fe.caja",
        inverse_name="sucursal_id",
        string="Cajas",
    )

    _sql_constraints = [
        (
            "l10n_cr_fe_sucursal_numero_company_uniq",
            "unique(company_id, numero)",
            "El número de sucursal Hacienda debe ser único por compañía.",
        ),
    ]

    @api.depends("numero", "name")
    def _compute_display_name(self):
        for sucursal in self:
            sucursal.display_name = f"{int(sucursal.numero or 0):03d} — {sucursal.name or ''}"

    @api.constrains("numero")
    def _validar_numero_sucursal(self):
        for sucursal in self:
            if sucursal.numero < 1 or sucursal.numero > 999:
                raise ValidationError(
                    _("El número de sucursal Hacienda debe estar entre 1 y 999.")
                )

    def write(self, vals):
        numeros_anteriores = {}
        if "numero" in vals:
            numeros_anteriores = {sucursal.id: sucursal.numero for sucursal in self}
        resultado = super().write(vals)
        if numeros_anteriores:
            for sucursal in self:
                if sucursal.numero != numeros_anteriores.get(sucursal.id):
                    sucursal.caja_ids._l10n_cr_fe_renombrar_codigos_secuencia(
                        numero_sucursal_anterior=numeros_anteriores[sucursal.id],
                    )
        return resultado

    def action_archivar_si_no_es_default(self):
        self.ensure_one()
        self._l10n_cr_fe_impedir_archivar_si_default()
        self.active = False
        self.caja_ids.write({"active": False})
        return True

    def _l10n_cr_fe_impedir_archivar_si_default(self):
        self.ensure_one()
        companias = self.env["res.company"].sudo().search(
            [("l10n_cr_fe_sucursal_id", "=", self.id)]
        )
        if companias:
            raise UserError(
                _(
                    "No se puede archivar la sucursal «%(nombre)s»: es la sucursal "
                    "predeterminada de %(compania)s. Elija otra sucursal por defecto primero."
                )
                % {"nombre": self.display_name, "compania": companias[:1].name}
            )


class L10nCrFeCaja(models.Model):
    _name = "l10n_cr.fe.caja"
    _description = "Caja / terminal FE Hacienda CR"
    _order = "sucursal_id, numero, id"

    name = fields.Char(string="Nombre", required=True)
    numero = fields.Integer(
        string="Número Hacienda",
        required=True,
        default=1,
        help="Posiciones 4-8 del consecutivo (00001-99999).",
    )
    active = fields.Boolean(default=True)
    sucursal_id = fields.Many2one(
        comodel_name="l10n_cr.fe.sucursal",
        string="Sucursal",
        required=True,
        ondelete="restrict",
        index=True,
    )
    company_id = fields.Many2one(
        related="sucursal_id.company_id",
        store=True,
        index=True,
        readonly=True,
    )

    _sql_constraints = [
        (
            "l10n_cr_fe_caja_numero_sucursal_uniq",
            "unique(sucursal_id, numero)",
            "El número de caja Hacienda debe ser único por sucursal.",
        ),
    ]

    @api.depends("numero", "name")
    def _compute_display_name(self):
        for caja in self:
            caja.display_name = f"{int(caja.numero or 0):05d} — {caja.name or ''}"

    @api.constrains("numero")
    def _validar_numero_caja(self):
        for caja in self:
            if caja.numero < 1 or caja.numero > 99999:
                raise ValidationError(
                    _("El número de caja Hacienda debe estar entre 1 y 99999.")
                )

    @api.model_create_multi
    def create(self, vals_list):
        cajas = super().create(vals_list)
        for caja in cajas:
            caja._l10n_cr_fe_asegurar_secuencias()
        return cajas

    def write(self, vals):
        anteriores = {}
        if "numero" in vals or "sucursal_id" in vals:
            anteriores = {
                caja.id: (caja.sucursal_id.numero, caja.numero) for caja in self
            }
        resultado = super().write(vals)
        if anteriores:
            for caja in self:
                sucursal_ant, numero_ant = anteriores[caja.id]
                if sucursal_ant != caja.sucursal_id.numero or numero_ant != caja.numero:
                    caja._l10n_cr_fe_renombrar_codigos_secuencia(
                        numero_sucursal_anterior=sucursal_ant,
                        numero_caja_anterior=numero_ant,
                    )
        return resultado

    def action_archivar_si_no_es_default(self):
        self.ensure_one()
        self._l10n_cr_fe_impedir_archivar_si_default()
        self.active = False
        return True

    def _l10n_cr_fe_impedir_archivar_si_default(self):
        self.ensure_one()
        companias = self.env["res.company"].sudo().search(
            [("l10n_cr_fe_caja_id", "=", self.id)]
        )
        if companias:
            raise UserError(
                _(
                    "No se puede archivar la caja «%(nombre)s»: es la caja "
                    "predeterminada de %(compania)s. Elija otra caja por defecto primero."
                )
                % {"nombre": self.display_name, "compania": companias[:1].name}
            )

    def _l10n_cr_fe_asegurar_secuencias(self):
        """Crea las secuencias 01–09 de esta caja si faltan."""
        for caja in self:
            company = caja.company_id
            for tipo in company._L10N_CR_FE_TIPOS_SECUENCIA:
                company._l10n_cr_fe_get_or_create_sequence(tipo, caja=caja)
        return True

    def _l10n_cr_fe_renombrar_codigos_secuencia(
        self,
        numero_sucursal_anterior=None,
        numero_caja_anterior=None,
    ):
        Sequence = self.env["ir.sequence"].sudo()
        for caja in self:
            company = caja.company_id
            sucursal_num = (
                int(numero_sucursal_anterior)
                if numero_sucursal_anterior is not None
                else int(caja.sucursal_id.numero)
            )
            caja_num = (
                int(numero_caja_anterior)
                if numero_caja_anterior is not None
                else int(caja.numero)
            )
            for tipo in company._L10N_CR_FE_TIPOS_SECUENCIA:
                codigo_viejo = company._l10n_cr_fe_sequence_code(
                    tipo,
                    numero_sucursal=sucursal_num,
                    numero_caja=caja_num,
                )
                codigo_nuevo = company._l10n_cr_fe_sequence_code(tipo, caja=caja)
                if codigo_viejo == codigo_nuevo:
                    continue
                secuencia = Sequence.search(
                    [("code", "=", codigo_viejo), ("company_id", "=", company.id)],
                    limit=1,
                )
                if secuencia:
                    secuencia.code = codigo_nuevo
