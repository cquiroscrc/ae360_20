# -*- coding: utf-8 -*-
"""Lectura/escritura de ajustes de recepción para el dashboard AE360 FE."""

from odoo import _, api, models
from odoo.exceptions import AccessError

CAMPOS_RECEPCION_COMPANIA = (
    "l10n_ae360_fe_reception_auto_enabled",
    "l10n_ae360_fe_reception_auto_default_policy",
    "l10n_ae360_fe_reception_auto_only_mapped_partner",
    "l10n_ae360_fe_reception_auto_max_amount_crc",
    "l10n_ae360_fe_reception_auto_reason_accept",
    "l10n_ae360_fe_reception_auto_reason_partial",
    "l10n_ae360_fe_reception_auto_reason_reject",
)


class Ae360FeReceptionPanel(models.AbstractModel):
    _name = "ae360.fe.reception.panel"
    _description = "Panel recepción FE (dashboard)"

    def _usuario_puede_panel_recepcion(self):
        usuario = self.env.user
        return usuario.has_group("base.group_system") or usuario.has_group(
            "account.group_account_manager"
        ) or usuario.has_group("account.group_account_invoice")

    @api.model
    def obtener_valores_panel_recepcion(self):
        if not self._usuario_puede_panel_recepcion():
            raise AccessError(_("No tiene permiso para los ajustes de recepción del panel."))
        compania = self.env.company
        if compania not in self.env.companies:
            raise AccessError(_("La compañía activa no está permitida para su usuario."))
        return {
            "l10n_cr_fe_habilitado": bool(compania.l10n_cr_fe_habilitado),
            "l10n_ae360_fe_reception_auto_enabled": bool(compania.l10n_ae360_fe_reception_auto_enabled),
            "l10n_ae360_fe_reception_auto_default_policy": compania.l10n_ae360_fe_reception_auto_default_policy
            or "manual",
            "l10n_ae360_fe_reception_auto_only_mapped_partner": bool(
                compania.l10n_ae360_fe_reception_auto_only_mapped_partner
            ),
            "l10n_ae360_fe_reception_auto_max_amount_crc": float(
                compania.l10n_ae360_fe_reception_auto_max_amount_crc or 0.0
            ),
            "l10n_ae360_fe_reception_auto_reason_accept": compania.l10n_ae360_fe_reception_auto_reason_accept
            or "",
            "l10n_ae360_fe_reception_auto_reason_partial": compania.l10n_ae360_fe_reception_auto_reason_partial
            or "",
            "l10n_ae360_fe_reception_auto_reason_reject": compania.l10n_ae360_fe_reception_auto_reason_reject
            or "",
        }

    @api.model
    def guardar_valores_panel_recepcion(self, valores):
        if not self._usuario_puede_panel_recepcion():
            raise AccessError(_("No tiene permiso para los ajustes de recepción del panel."))
        if not isinstance(valores, dict):
            raise AccessError(_("Datos inválidos."))
        compania = self.env.company
        if compania not in self.env.companies:
            raise AccessError(_("La compañía activa no está permitida para su usuario."))
        valores_guardar = {}
        for nombre in CAMPOS_RECEPCION_COMPANIA:
            if nombre in valores:
                valores_guardar[nombre] = valores[nombre]
        if valores_guardar:
            compania.write(valores_guardar)
        return {"ok": True}
