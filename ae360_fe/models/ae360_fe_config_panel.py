# -*- coding: utf-8 -*-
"""API de lectura/escritura para la configuración FE en el dashboard (sin res.config.settings)."""

import base64
import json
import logging
from collections import Counter
from decimal import Decimal, InvalidOperation
from datetime import date, datetime, time, timedelta, timezone
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from odoo.addons.ae360_fe.cr_fe_services.hacienda.hacienda_client import obtener_informe_monitoreo_hacienda
from odoo.addons.ae360_fe.models.l10n_cr_ubicacion import (
    codigo_xml_canton_cr,
    codigo_xml_distrito_cr,
    codigo_xml_provincia_cr,
)
# Estados con envío real a Hacienda (para listados y KPIs del panel).
_ESTADOS_FE_ENVIADO_DASHBOARD = (
    "enviado",
    "procesando",
    "aceptado",
    "aceptado_par",
    "rechazado",
    "error",
    "contingencia",
)
# En trámite: aún no tienen respuesta final (no van a «Errores» ni «Pendientes»).
_ESTADOS_FE_EN_TRAMITE_COLA = ("en_cola", "procesando", "enviado")

CAMPOS_COMPANIA_PANEL = (
    "l10n_cr_fe_habilitado",
    "l10n_cr_fe_ambiente",
    "l10n_cr_fe_usuario_atv",
    "l10n_cr_fe_contrasena_atv",
    "l10n_cr_fe_waf_cookie",
)

CAMPOS_AUTOMATIZACION_FE = (
    "l10n_cr_fe_cron_emision_intervalo_min",
    "l10n_cr_fe_cron_emision_lote",
    "l10n_cr_fe_correo_auto_tras_emision",
    "l10n_cr_fe_correo_intervalo_seg",
)

CAMPOS_EMISOR_COMPANIA = (
    "country_id",
    "l10n_cr_fe_cedula_tipo",
    "vat",
    "l10n_cr_fe_actividad_id",
    "l10n_cr_fe_actividad",
    "l10n_cr_fe_sucursal_id",
    "l10n_cr_fe_caja_id",
    "l10n_cr_fe_situacion_comprobante_global",
    "l10n_cr_ubicacion_provincia_id",
    "l10n_cr_ubicacion_canton_id",
    "l10n_cr_ubicacion_distrito_id",
    "l10n_cr_barrio_id",
    "l10n_cr_provincia",
    "l10n_cr_canton",
    "l10n_cr_distrito",
    "l10n_cr_barrio",
    "l10n_cr_fe_timeout",
    "l10n_cr_fe_max_reintentos",
    "l10n_cr_fe_validar_xml_xsd",
)

_logger = logging.getLogger(__name__)

_TAGS_TOTALES_RESUMEN_FE = (
    "TotalServGravados",
    "TotalServExentos",
    "TotalMercanciasGravadas",
    "TotalMercanciasExentas",
    "TotalGravado",
    "TotalExento",
    "TotalVenta",
    "TotalDescuentos",
    "TotalVentaNeta",
    "TotalImpuesto",
    "TotalComprobante",
)


class Ae360FeConfigPanel(models.AbstractModel):
    _name = "ae360.fe.config.panel"
    _description = "Panel configuración FE (dashboard AE360 FE)"

    def _usuario_puede_panel_fe(self):
        usuario = self.env.user
        return usuario.has_group("base.group_system") or usuario.has_group(
            "account.group_account_manager"
        ) or usuario.has_group("account.group_account_invoice")

    def _lista_paises_para_selector(self):
        return self.env["res.country"].sudo().search_read(
            [],
            ["id", "name"],
            order="name",
            limit=400,
        )

    def _valores_emisor_para_panel(self, compania):
        comp_sudo = compania.sudo()
        pais = compania.country_id
        comp_sudo._l10n_cr_fe_asegurar_sucursal_caja_default()
        listas = self._listas_sucursales_cajas_panel(compania)
        return {
            "country_id": pais.id if pais else False,
            "l10n_cr_fe_cedula_tipo": compania.l10n_cr_fe_cedula_tipo or "02",
            "vat": (compania.vat or "").strip(),
            "l10n_cr_fe_actividad_id": compania.l10n_cr_fe_actividad_id.id
            if compania.l10n_cr_fe_actividad_id
            else False,
            "l10n_cr_fe_actividad_id_display_name": compania.l10n_cr_fe_actividad_id.display_name
            if compania.l10n_cr_fe_actividad_id
            else False,
            "l10n_cr_fe_actividad": (compania.l10n_cr_fe_actividad or "").strip(),
            "l10n_cr_fe_sucursal_id": compania.l10n_cr_fe_sucursal_id.id
            if compania.l10n_cr_fe_sucursal_id
            else False,
            "l10n_cr_fe_caja_id": compania.l10n_cr_fe_caja_id.id
            if compania.l10n_cr_fe_caja_id
            else False,
            "lista_sucursales_fe": listas["sucursales"],
            "lista_cajas_fe": listas["cajas"],
            "l10n_cr_fe_situacion_comprobante_global": (
                compania.l10n_cr_fe_situacion_comprobante_global or ""
            ),
            "l10n_cr_ubicacion_provincia_id": compania.l10n_cr_ubicacion_provincia_id.id
            if compania.l10n_cr_ubicacion_provincia_id
            else False,
            "l10n_cr_ubicacion_provincia_id_display_name": compania.l10n_cr_ubicacion_provincia_id.display_name
            if compania.l10n_cr_ubicacion_provincia_id
            else False,
            "l10n_cr_ubicacion_canton_id": compania.l10n_cr_ubicacion_canton_id.id
            if compania.l10n_cr_ubicacion_canton_id
            else False,
            "l10n_cr_ubicacion_canton_id_display_name": compania.l10n_cr_ubicacion_canton_id.display_name
            if compania.l10n_cr_ubicacion_canton_id
            else False,
            "l10n_cr_ubicacion_distrito_id": compania.l10n_cr_ubicacion_distrito_id.id
            if compania.l10n_cr_ubicacion_distrito_id
            else False,
            "l10n_cr_ubicacion_distrito_id_display_name": compania.l10n_cr_ubicacion_distrito_id.display_name
            if compania.l10n_cr_ubicacion_distrito_id
            else False,
            "l10n_cr_barrio_id": compania.l10n_cr_barrio_id.id if compania.l10n_cr_barrio_id else False,
            "l10n_cr_barrio_id_display_name": compania.l10n_cr_barrio_id.display_name
            if compania.l10n_cr_barrio_id
            else False,
            "l10n_cr_provincia": (compania.l10n_cr_provincia or "").strip() or "1",
            "l10n_cr_canton": (compania.l10n_cr_canton or "").strip() or "01",
            "l10n_cr_distrito": (compania.l10n_cr_distrito or "").strip() or "01",
            "l10n_cr_barrio": (compania.l10n_cr_barrio or "").strip(),
            "l10n_cr_fe_timeout": int(compania.l10n_cr_fe_timeout or 10),
            "l10n_cr_fe_max_reintentos": int(compania.l10n_cr_fe_max_reintentos or 3),
            "l10n_cr_fe_validar_xml_xsd": bool(compania.l10n_cr_fe_validar_xml_xsd),
            "l10n_cr_fe_cron_emision_intervalo_min": int(compania.l10n_cr_fe_cron_emision_intervalo_min or 15),
            "l10n_cr_fe_cron_emision_lote": int(compania.l10n_cr_fe_cron_emision_lote or 10),
            "l10n_cr_fe_correo_auto_tras_emision": bool(compania.l10n_cr_fe_correo_auto_tras_emision),
            "l10n_cr_fe_correo_intervalo_seg": int(compania.l10n_cr_fe_correo_intervalo_seg or 45),
            "l10n_cr_fe_certificado_registrado": bool(compania._l10n_cr_fe_certificado_raw_para_crypto()),
            "l10n_cr_fe_certificado_tamano_bytes": compania._l10n_cr_fe_certificado_tamano_bytes(),
            "hay_pin_certificado_guardada": bool((comp_sudo.l10n_cr_fe_pin_certificado or "").strip()),
            "l10n_cr_fe_certificado_fname": (comp_sudo.l10n_cr_fe_certificado_fname or "").strip(),
            "l10n_cr_fe_cert_vencimiento": comp_sudo.l10n_cr_fe_cert_vencimiento
            and fields.Date.to_string(comp_sudo.l10n_cr_fe_cert_vencimiento)
            or "",
            "l10n_cr_fe_cert_subject": (comp_sudo.l10n_cr_fe_cert_subject or "").strip(),
            "l10n_cr_fe_cert_metadatos_servidor_ok": bool(
                comp_sudo.l10n_cr_fe_cert_vencimiento
                and (comp_sudo.l10n_cr_fe_cert_subject or "").strip()
                and not (comp_sudo.l10n_cr_fe_cert_subject or "").strip().startswith("Error:")
            ),
            "lista_paises": self._lista_paises_para_selector(),
            "lista_tipo_identificacion_cr": self.env[
                "l10n_cr.codigo_catalogo_fe"
            ].opciones_panel_por_clave_familia("tipo_identificacion_cr"),
        }

    def _listas_sucursales_cajas_panel(self, compania):
        sucursales = (
            self.env["l10n_cr.fe.sucursal"]
            .sudo()
            .search([("company_id", "=", compania.id)])
        )
        cajas = (
            self.env["l10n_cr.fe.caja"]
            .sudo()
            .search([("company_id", "=", compania.id)])
        )
        return {
            "sucursales": [
                {
                    "id": suc.id,
                    "name": suc.name or "",
                    "numero": int(suc.numero or 0),
                    "numero_txt": f"{int(suc.numero or 0):03d}",
                    "display": suc.display_name,
                    "es_default": suc.id == compania.l10n_cr_fe_sucursal_id.id,
                }
                for suc in sucursales
            ],
            "cajas": [
                {
                    "id": caja.id,
                    "sucursal_id": caja.sucursal_id.id,
                    "name": caja.name or "",
                    "numero": int(caja.numero or 0),
                    "numero_txt": f"{int(caja.numero or 0):05d}",
                    "display": caja.display_name,
                    "es_default": caja.id == compania.l10n_cr_fe_caja_id.id,
                }
                for caja in cajas
            ],
        }

    @api.model
    def obtener_opciones_ubicacion_fe(self, provincia_id=None, canton_id=None, distrito_id=None):
        """Listas para selects en cascada (provincia → cantón → distrito → barrio)."""
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para la configuración FE del panel."))
        provincias = self.env["l10n_cr.ubicacion.provincia"].sudo().search_read(
            [],
            ["id", "nombre", "codigo"],
            order="codigo",
            limit=500,
        )
        cantones = []
        if provincia_id:
            try:
                pid = int(provincia_id)
            except (TypeError, ValueError):
                pid = 0
            if pid:
                cantones = self.env["l10n_cr.ubicacion.canton"].sudo().search_read(
                    [("provincia_id", "=", pid)],
                    ["id", "nombre", "codigo"],
                    order="codigo",
                    limit=500,
                )
        distritos = []
        if canton_id:
            try:
                cid = int(canton_id)
            except (TypeError, ValueError):
                cid = 0
            if cid:
                distritos = self.env["l10n_cr.ubicacion.distrito"].sudo().search_read(
                    [("canton_id", "=", cid)],
                    ["id", "nombre", "codigo"],
                    order="codigo",
                    limit=500,
                )
        barrios = []
        if distrito_id:
            try:
                did = int(distrito_id)
            except (TypeError, ValueError):
                did = 0
            if did:
                barrios = self.env["l10n_cr.ubicacion.barrio"].sudo().search_read(
                    [("distrito_id", "=", did)],
                    ["id", "nombre", "codigo"],
                    order="codigo",
                    limit=800,
                )
        return {
            "provincias": provincias,
            "cantones": cantones,
            "distritos": distritos,
            "barrios": barrios,
        }

    @api.model
    def _url_parametro_con_defecto(self, icp, clave, url_defecto):
        """Lee un parámetro URL y, si está vacío, persiste el valor oficial."""
        valor = (icp.get_param(clave) or "").strip()
        if not valor and url_defecto:
            valor = url_defecto
            icp.set_param(clave, valor)
        return valor

    @api.model
    def obtener_valores_panel(self):
        """Devuelve valores actuales para el formulario del dashboard."""
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para la configuración FE del panel."))
        compania = self.env.company
        if compania not in self.env.companies:
            raise AccessError(_("La compañía activa no está permitida para su usuario."))
        es_sistema = self.env.user.has_group("base.group_system")
        resultado = {
            "l10n_cr_fe_habilitado": bool(compania.l10n_cr_fe_habilitado),
            "l10n_cr_fe_ambiente": compania.l10n_cr_fe_ambiente or "staging",
            "l10n_cr_fe_usuario_atv": (compania.l10n_cr_fe_usuario_atv or "").strip(),
            "muestra_catalogos_admin": False,
            "muestra_contrasena_atv_en_panel": es_sistema,
            "hay_contrasena_atv_guardada": False,
            "hay_cookie_waf_guardada": False,
            "l10n_cr_fe_contrasena_atv": "",
            "l10n_cr_fe_waf_cookie": "",
        }
        resultado.update(self._valores_emisor_para_panel(compania))
        hay_pass = bool((compania.sudo().l10n_cr_fe_contrasena_atv or "").strip())
        resultado["hay_contrasena_atv_guardada"] = hay_pass
        if es_sistema:
            resultado["l10n_cr_fe_contrasena_atv"] = (compania.sudo().l10n_cr_fe_contrasena_atv or "")
            resultado["l10n_cr_fe_waf_cookie"] = (compania.sudo().l10n_cr_fe_waf_cookie or "").strip()
            resultado["hay_cookie_waf_guardada"] = bool(resultado["l10n_cr_fe_waf_cookie"])
        if es_sistema:
            resultado["muestra_catalogos_admin"] = True
            icp = self.env["ir.config_parameter"].sudo()
            from odoo.addons.ae360_fe.models.l10n_cr_cabys_catalog import URL_CABYS_BCCR_DEFECTO
            from odoo.addons.ae360_fe.models.l10n_cr_ciiu_correspondencia import URL_CIIU_HACIENDA_DEFECTO

            resultado["ae360_fe_cabys_source_url"] = self._url_parametro_con_defecto(
                icp, "ae360_fe.cabys_source_url", URL_CABYS_BCCR_DEFECTO
            )
            resultado["ae360_fe_ubicacion_cr_codificacion_url"] = (
                icp.get_param("ae360_fe.ubicacion_cr_codificacion_url") or ""
            ).strip()
            timeout_raw = icp.get_param("ae360_fe.ubicacion_cr_sync_timeout", "120")
            try:
                resultado["ae360_fe_ubicacion_cr_sync_timeout"] = int(timeout_raw)
            except (TypeError, ValueError):
                resultado["ae360_fe_ubicacion_cr_sync_timeout"] = 120
            sync_raw = (icp.get_param("ae360_fe.ubicacion_cr_sync_enabled", "True") or "True").lower()
            resultado["ae360_fe_ubicacion_cr_sync_enabled"] = sync_raw in ("1", "true", "yes")
            resultado["ae360_fe_ciiu_correspondencia_url"] = self._url_parametro_con_defecto(
                icp, "ae360_fe.ciiu_correspondencia_url", URL_CIIU_HACIENDA_DEFECTO
            )
        return resultado

    def _normalizar_id_m2o(self, valor):
        if valor in (False, None, "", 0, "0"):
            return False
        try:
            return int(valor)
        except (TypeError, ValueError):
            return False

    @api.model
    def guardar_valores_panel(self, valores):
        """Persiste cambios desde el dashboard (compañía + parámetros globales si es admin)."""
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para la configuración FE del panel."))
        if not isinstance(valores, dict):
            raise AccessError(_("Datos inválidos."))
        compania = self.env.company
        if compania not in self.env.companies:
            raise AccessError(_("La compañía activa no está permitida para su usuario."))
        es_sistema = self.env.user.has_group("base.group_system")
        valores_compania = {}
        for nombre_campo in CAMPOS_COMPANIA_PANEL:
            if nombre_campo not in valores:
                continue
            if nombre_campo in ("l10n_cr_fe_contrasena_atv", "l10n_cr_fe_waf_cookie") and not es_sistema:
                continue
            if nombre_campo == "l10n_cr_fe_waf_cookie":
                valores_compania[nombre_campo] = (valores.get(nombre_campo) or "").strip() or False
                continue
            valores_compania[nombre_campo] = valores[nombre_campo]
        for nombre_campo in CAMPOS_EMISOR_COMPANIA:
            if nombre_campo not in valores:
                continue
            if nombre_campo == "country_id":
                valores_compania["country_id"] = self._normalizar_id_m2o(valores.get("country_id"))
                continue
            if nombre_campo.endswith("_id"):
                valores_compania[nombre_campo] = self._normalizar_id_m2o(valores.get(nombre_campo))
                continue
            if nombre_campo == "l10n_cr_fe_actividad" and self._normalizar_id_m2o(
                valores.get("l10n_cr_fe_actividad_id")
            ):
                # El Many2one es la fuente de verdad; no re-resolver por subclase TRIBU ambigua.
                continue
            if nombre_campo in ("l10n_cr_fe_timeout", "l10n_cr_fe_max_reintentos"):
                try:
                    valores_compania[nombre_campo] = int(valores.get(nombre_campo))
                except (TypeError, ValueError):
                    continue
                continue
            if nombre_campo == "l10n_cr_fe_situacion_comprobante_global":
                situacion = (valores.get(nombre_campo) or "").strip()
                valores_compania[nombre_campo] = situacion if situacion in ("", "1", "2", "3") else ""
                continue
            if nombre_campo == "l10n_cr_fe_validar_xml_xsd":
                valores_compania[nombre_campo] = bool(valores.get(nombre_campo))
                continue
            if nombre_campo == "l10n_cr_provincia":
                valores_compania[nombre_campo] = codigo_xml_provincia_cr(valores.get(nombre_campo))
                continue
            if nombre_campo == "l10n_cr_canton":
                valores_compania[nombre_campo] = codigo_xml_canton_cr(valores.get(nombre_campo))
                continue
            if nombre_campo == "l10n_cr_distrito":
                valores_compania[nombre_campo] = codigo_xml_distrito_cr(valores.get(nombre_campo))
                continue
            valores_compania[nombre_campo] = valores.get(nombre_campo)

        if es_sistema:
            if valores.get("l10n_cr_fe_certificado_limpiar"):
                valores_compania["l10n_cr_fe_certificado"] = False
                valores_compania["l10n_cr_fe_certificado_fname"] = False
                valores_compania["l10n_cr_fe_pin_certificado"] = False
            else:
                b64 = (valores.get("l10n_cr_fe_certificado_base64") or "").strip()
                if b64:
                    try:
                        bytes_crudos = base64.b64decode(b64)
                    except (TypeError, ValueError, base64.binascii.Error) as exc:
                        raise AccessError(_("El certificado .p12 no es un Base64 válido.")) from exc
                    Company = self.env["res.company"]
                    bytes_norm = Company._l10n_cr_fe_normalizar_certificado_binario(bytes_crudos)
                    if not bytes_norm or not Company._l10n_cr_fe_certificado_parece_der_pkcs12(bytes_norm):
                        raise UserError(
                            _("El archivo .p12 está vacío o no se reconoce como PKCS#12 válido.")
                        )
                    pin_prueba = (
                        (valores.get("l10n_cr_fe_pin_certificado") or "").strip()
                        or (compania.sudo().l10n_cr_fe_pin_certificado or "").strip()
                    )
                    if not pin_prueba:
                        raise UserError(
                            _("Indique el PIN del certificado para guardar el archivo .p12.")
                        )
                    # Ruta rápida al guardar: solo PIN UTF-8 (evita timeouts / ConnectionLost en el navegador).
                    metadatos = Company._l10n_cr_fe_metadata_certificado_p12(
                        bytes_norm,
                        pin_prueba,
                        solo_pin_utf8=True,
                    )
                    if not metadatos.get("ok"):
                        raise UserError(
                            metadatos.get("mensaje_error")
                            or _("No se pudo validar el .p12 con el PIN indicado.")
                        )
                    # Odoo Binary (attachment): ``datas`` debe ir en Base64; DER crudo se corrompe al guardar.
                    valores_compania["l10n_cr_fe_certificado"] = base64.b64encode(bytes_norm)
                if "l10n_cr_fe_certificado_fname" in valores:
                    valores_compania["l10n_cr_fe_certificado_fname"] = (
                        valores.get("l10n_cr_fe_certificado_fname") or ""
                    ).strip() or False
                if "l10n_cr_fe_pin_certificado" in valores:
                    pin_bruto = valores.get("l10n_cr_fe_pin_certificado")
                    if pin_bruto in (None, False):
                        pass
                    else:
                        pin_str = str(pin_bruto).strip()
                        if pin_str:
                            valores_compania["l10n_cr_fe_pin_certificado"] = pin_str

        for nombre_campo in CAMPOS_AUTOMATIZACION_FE:
            if nombre_campo not in valores:
                continue
            if nombre_campo == "l10n_cr_fe_correo_auto_tras_emision":
                valores_compania[nombre_campo] = bool(valores.get(nombre_campo))
            else:
                try:
                    entero = int(valores.get(nombre_campo))
                except (TypeError, ValueError):
                    continue
                if nombre_campo == "l10n_cr_fe_cron_emision_intervalo_min":
                    entero = max(5, min(entero, 1440))
                elif nombre_campo == "l10n_cr_fe_cron_emision_lote":
                    entero = max(1, min(entero, 50))
                elif nombre_campo == "l10n_cr_fe_correo_intervalo_seg":
                    entero = max(10, min(entero, 600))
                valores_compania[nombre_campo] = entero
        sucursal_id_vals = valores_compania.get(
            "l10n_cr_fe_sucursal_id",
            compania.l10n_cr_fe_sucursal_id.id if compania.l10n_cr_fe_sucursal_id else False,
        )
        caja_id_vals = valores_compania.get(
            "l10n_cr_fe_caja_id",
            compania.l10n_cr_fe_caja_id.id if compania.l10n_cr_fe_caja_id else False,
        )
        if sucursal_id_vals and caja_id_vals:
            caja_sel = self.env["l10n_cr.fe.caja"].sudo().browse(caja_id_vals)
            if caja_sel.exists() and caja_sel.sucursal_id.id != sucursal_id_vals:
                primera = self.env["l10n_cr.fe.caja"].sudo().search(
                    [("sucursal_id", "=", sucursal_id_vals)],
                    limit=1,
                )
                valores_compania["l10n_cr_fe_caja_id"] = primera.id if primera else False
        if valores_compania:
            # No borrar contraseña ATV si el panel envía vacío (campo no tocado / autofill).
            if (
                "l10n_cr_fe_contrasena_atv" in valores_compania
                and not str(valores_compania.get("l10n_cr_fe_contrasena_atv") or "").strip()
                and (compania.sudo().l10n_cr_fe_contrasena_atv or "").strip()
            ):
                valores_compania.pop("l10n_cr_fe_contrasena_atv", None)
            tocaba_credenciales = any(
                c in valores_compania
                for c in (
                    "l10n_cr_fe_usuario_atv",
                    "l10n_cr_fe_contrasena_atv",
                    "l10n_cr_fe_waf_cookie",
                    "l10n_cr_fe_ambiente",
                )
            )
            compania.write(valores_compania)
            if tocaba_credenciales:
                self._invalidar_cache_estado_hacienda()
            if any(
                c in valores_compania
                for c in ("l10n_cr_fe_cron_emision_intervalo_min", "l10n_cr_fe_cron_emision_lote")
            ):
                compania._l10n_cr_fe_sincronizar_cron_emision()
        if es_sistema:
            icp = self.env["ir.config_parameter"].sudo()
            from odoo.addons.ae360_fe.models.l10n_cr_cabys_catalog import URL_CABYS_BCCR_DEFECTO
            from odoo.addons.ae360_fe.models.l10n_cr_ciiu_correspondencia import URL_CIIU_HACIENDA_DEFECTO

            if "ae360_fe_cabys_source_url" in valores:
                icp.set_param(
                    "ae360_fe.cabys_source_url",
                    (valores.get("ae360_fe_cabys_source_url") or "").strip() or URL_CABYS_BCCR_DEFECTO,
                )
            if "ae360_fe_ubicacion_cr_codificacion_url" in valores:
                icp.set_param(
                    "ae360_fe.ubicacion_cr_codificacion_url",
                    (valores.get("ae360_fe_ubicacion_cr_codificacion_url") or "").strip() or "",
                )
            if "ae360_fe_ubicacion_cr_sync_timeout" in valores:
                try:
                    segundos = int(valores.get("ae360_fe_ubicacion_cr_sync_timeout"))
                except (TypeError, ValueError):
                    segundos = 120
                segundos = max(5, min(segundos, 3600))
                icp.set_param("ae360_fe.ubicacion_cr_sync_timeout", repr(segundos))
            if "ae360_fe_ubicacion_cr_sync_enabled" in valores:
                marcas = valores.get("ae360_fe_ubicacion_cr_sync_enabled")
                icp.set_param(
                    "ae360_fe.ubicacion_cr_sync_enabled",
                    "True" if marcas in (True, "true", "1", 1) else "False",
                )
            if "ae360_fe_ciiu_correspondencia_url" in valores:
                icp.set_param(
                    "ae360_fe.ciiu_correspondencia_url",
                    (valores.get("ae360_fe_ciiu_correspondencia_url") or "").strip()
                    or URL_CIIU_HACIENDA_DEFECTO,
                )
        return {"ok": True}

    @api.model
    def inspeccionar_certificado_p12_con_pin(self, pin_temporal=None, certificado_base64=None):
        """Devuelve metadatos del .p12 de la compañía activa.

        Si *pin_temporal* viene vacío, se usa el PIN ya guardado en la compañía (solo administrador).
        Si *certificado_base64* se envía, se valida ese contenido (archivo aún no guardado en la compañía).
        """
        if not self.env.user.has_group("base.group_system"):
            raise AccessError(
                _("Solo administradores del sistema pueden consultar o validar el certificado .p12.")
            )
        compania = self.env.company
        if compania not in self.env.companies:
            raise AccessError(_("La compañía activa no está permitida para su usuario."))
        Company = self.env["res.company"]
        pin_raw = "" if pin_temporal in (None, False) else str(pin_temporal)
        pin = pin_raw.strip() or (compania.sudo().l10n_cr_fe_pin_certificado or "").strip()
        if not pin:
            raise UserError(
                _("Escriba el PIN en «PIN del certificado» o guarde el emisor con PIN para validar.")
            )
        b64 = (certificado_base64 or "").strip()
        if b64:
            try:
                bytes_crudos = base64.b64decode(b64)
            except (TypeError, ValueError, base64.binascii.Error) as exc:
                raise UserError(_("El certificado .p12 no es un Base64 válido.")) from exc
            contenido = Company._l10n_cr_fe_normalizar_certificado_binario(bytes_crudos)
            if not contenido:
                return {
                    "ok": False,
                    "mensaje": _("El archivo .p12 está vacío o no se reconoce como PKCS#12 válido."),
                }
            # UTF-8: evita encodings (p. ej. UTF-16) que provocan panic en OpenSSL/pyo3.
            metadatos = Company._l10n_cr_fe_metadata_certificado_p12(
                contenido, pin, solo_pin_utf8=True
            )
        else:
            contenido_guardado = compania.sudo()._l10n_cr_fe_certificado_raw_para_crypto()
            metadatos = Company._l10n_cr_fe_metadata_certificado_p12(
                contenido_guardado, pin, solo_pin_utf8=True
            )
            if not metadatos.get("ok"):
                # Reintento con latin-1 si aplica (nunca UTF-16).
                metadatos = Company._l10n_cr_fe_metadata_certificado_p12(
                    contenido_guardado, pin, solo_pin_utf8=False
                )
        if metadatos.get("ok"):
            venc = metadatos.get("vencimiento")
            return {
                "ok": True,
                "asunto": metadatos.get("asunto") or "",
                "emisor": metadatos.get("emisor") or "",
                "vencimiento": fields.Date.to_string(venc) if venc else "",
                "numero_serie": metadatos.get("numero_serie") or "",
            }
        return {
            "ok": False,
            "mensaje": (metadatos.get("mensaje_error") or _("No se pudo leer el certificado.")).strip(),
        }

    @api.model
    def ejecutar_prueba_conexion_fe(self):
        """Delega en la compañía activa (mismo comportamiento que el botón en la ficha)."""
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para probar la conexión FE."))
        compania = self.env.company
        if compania not in self.env.companies:
            raise AccessError(_("La compañía activa no está permitida para su usuario."))
        return compania.action_fe_test_conexion()

    # --------------------------
    # Estado APIs Hacienda (sonda directa idp + api oficiales)
    # --------------------------
    @api.model
    def cron_actualizar_estado_hacienda(self):
        """Cron: refresca cache del estado de APIs FE CR (sin servicios de terceros)."""
        icp = self.env["ir.config_parameter"].sudo()
        try:
            compania = self.env.company.sudo()
            usuario_atv = (compania.l10n_cr_fe_usuario_atv or "").strip()
            contrasena_atv = (compania.l10n_cr_fe_contrasena_atv or "").strip()
            payload = obtener_informe_monitoreo_hacienda(
                timeout=12,
                usuario_atv=usuario_atv or None,
                contrasena_atv=contrasena_atv or None,
                cookie_header=(compania.l10n_cr_fe_waf_cookie or None),
            )
            icp.set_param("ae360_fe.hacienda_status_json", json.dumps(payload))
            icp.set_param("ae360_fe.hacienda_status_ok", "1")
            icp.set_param("ae360_fe.hacienda_status_last_ok", datetime.utcnow().isoformat())
        except Exception as exc:  # noqa: BLE001
            _logger.warning("ae360_fe: no se pudo actualizar estado Hacienda (%s)", exc)
            icp.set_param("ae360_fe.hacienda_status_ok", "0")
            icp.set_param("ae360_fe.hacienda_status_last_error", str(exc))
        return True

    @api.model
    def _leer_cache_estado_hacienda(self):
        icp = self.env["ir.config_parameter"].sudo()
        raw = icp.get_param("ae360_fe.hacienda_status_json")
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except Exception:  # noqa: BLE001
            return {}

    @api.model
    def _credenciales_atv_vivas_compania(self, compania=None):
        """Usuario + contraseña ATV realmente guardados (sudo; no depende de la caché)."""
        compania = (compania or self.env.company).sudo()
        usuario = (compania.l10n_cr_fe_usuario_atv or "").strip()
        contrasena = (compania.l10n_cr_fe_contrasena_atv or "").strip()
        return bool(usuario and contrasena)

    @api.model
    def _invalidar_cache_estado_hacienda(self):
        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param("ae360_fe.hacienda_status_json", "")

    @api.model
    def obtener_estado_hacienda_dashboard(self):
        """Lista amigable para la pestaña panel."""
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para ver estado de Hacienda."))
        data = self._leer_cache_estado_hacienda()
        entornos_cache = list(data.get("entornos") or [])
        cred_vivas = self._credenciales_atv_vivas_compania()
        muestra_antigua = (
            not data
            or not entornos_cache
            or int(data.get("informe_version") or 0) < 2
            or not isinstance(entornos_cache[0], dict)
            or "login_atv" not in entornos_cache[0]
            # Caché vieja: avisaba «sin credenciales» aunque ya estén guardadas.
            or (cred_vivas and not data.get("credenciales_atv_configuradas"))
            or ((not cred_vivas) and data.get("credenciales_atv_configuradas"))
        )
        if muestra_antigua:
            self.cron_actualizar_estado_hacienda()
            data = self._leer_cache_estado_hacienda()
        entornos = list(data.get("entornos") or [])
        cred_ok = bool(data.get("credenciales_atv_configuradas")) or cred_vivas
        texto_aviso = ""
        if not cred_ok:
            texto_aviso = _(
                "No hay credenciales ATV en la compañía activa. "
                "Configúrelas en la app AE360 FE, pestaña «Credenciales». "
                "La contraseña ATV solo la puede ver o guardar el administrador del sistema."
            )
        return {
            "fuente": data.get("fuente") or "directo_comprobanteselectronicos_go_cr",
            "credenciales_atv_configuradas": cred_ok,
            "texto_aviso": texto_aviso,
            "entornos": entornos,
            "url_documentacion": "https://www.hacienda.go.cr/docs",
        }

    # --------------------------
    # Pestañas nuevas dashboard
    # --------------------------
    @api.model
    def obtener_resumen_operativo_dashboard(self):
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para ver resumen operativo."))
        move_model = self.env["account.move"].sudo()
        hoy = fields.Date.context_today(self)
        base = [
            ("move_type", "in", ["out_invoice", "out_refund"]),
            ("invoice_date", "=", hoy),
        ]
        enviado = move_model.search_count(
            base
            + [
                (
                    "l10n_cr_fe_estado",
                    "in",
                    [
                        "enviado",
                        "procesando",
                        "aceptado",
                        "aceptado_par",
                        "rechazado",
                        "error",
                        "contingencia",
                    ],
                )
            ]
        )
        aceptado = move_model.search_count(base + [("l10n_cr_fe_estado", "in", ["aceptado", "aceptado_par"])])
        rechazado = move_model.search_count(base + [("l10n_cr_fe_estado", "=", "rechazado")])
        error = move_model.search_count(base + [("l10n_cr_fe_estado", "=", "error")])
        contingencia = move_model.search_count(base + [("l10n_cr_fe_estado", "=", "contingencia")])
        pendientes = move_model.search_count(
            base + [("l10n_cr_fe_estado", "in", ["pendiente", "en_cola", "enviado", "procesando"])]
        )
        tasa = round((aceptado / enviado) * 100, 2) if enviado else 0.0
        return {
            "fecha": str(hoy),
            "enviado": enviado,
            "aceptado": aceptado,
            "rechazado": rechazado,
            "error": error,
            "contingencia": contingencia,
            "pendientes": pendientes,
            "tasa_aceptacion": tasa,
        }

    @api.model
    def _fe_zona_horaria_dashboard(self):
        return ZoneInfo(self.env.user.tz or "America/Costa_Rica")

    @api.model
    def _fe_parsear_fecha_dashboard(self, valor):
        """Convierte un valor de fecha del panel a ``date`` o None si no es una fecha válida.

        El cliente antiguo a veces enviaba el ``limit`` como 2.º argumento posicional
        (entero); eso no debe interpretarse como fecha.
        """
        if valor in (None, False, ""):
            return None
        if isinstance(valor, datetime):
            return valor.date()
        if isinstance(valor, date) and not isinstance(valor, datetime):
            return valor
        if isinstance(valor, (int, float)):
            return None
        texto = str(valor).strip()
        if not texto or texto.isdigit():
            return None
        try:
            return fields.Date.from_string(texto[:10])
        except (TypeError, ValueError, IndexError):
            _logger.warning("ae360_fe: fecha de panel inválida %r; se ignora.", valor)
            return None

    @api.model
    def _fe_compat_args_rango_o_limite(self, fecha_desde_str=None, fecha_hasta_str=None, limit=50):
        """Admite API de rango ``(desde, hasta, limit)`` y la antigua ``(fecha, limit)``."""
        desde = self._fe_parsear_fecha_dashboard(fecha_desde_str)
        hasta = self._fe_parsear_fecha_dashboard(fecha_hasta_str)
        limite = limit
        # Cliente legacy: orm.call(..., [fecha, 25]) → el 25 llega como fecha_hasta_str.
        if hasta is None and isinstance(fecha_hasta_str, (int, float)) and not isinstance(
            fecha_hasta_str, bool
        ):
            limite = int(fecha_hasta_str)
        elif hasta is None and isinstance(fecha_hasta_str, str) and fecha_hasta_str.strip().isdigit():
            limite = int(fecha_hasta_str.strip())
        if not isinstance(limite, int) or limite <= 0:
            limite = 50
        return (
            desde.isoformat() if desde else None,
            hasta.isoformat() if hasta else None,
            limite,
        )

    @api.model
    def _fe_normalizar_rango_fechas_dashboard(self, fecha_desde_str=None, fecha_hasta_str=None):
        """Devuelve (desde, hasta) como date; por defecto el día de hoy en TZ usuario."""
        hoy = fields.Date.context_today(self)
        desde = self._fe_parsear_fecha_dashboard(fecha_desde_str) or hoy
        hasta = self._fe_parsear_fecha_dashboard(fecha_hasta_str) or desde
        if hasta < desde:
            desde, hasta = hasta, desde
        return desde, hasta

    @api.model
    def _fe_rango_datetime_envio_periodo(self, fecha_desde_str=None, fecha_hasta_str=None):
        """Convierte un rango de fechas (TZ usuario) a datetimes UTC para l10n_cr_fe_fecha_envio."""
        desde, hasta = self._fe_normalizar_rango_fechas_dashboard(
            fecha_desde_str, fecha_hasta_str
        )
        tz = self._fe_zona_horaria_dashboard()
        inicio_local = datetime.combine(desde, time.min).replace(tzinfo=tz)
        # time.max (23:59:59.999999) puede redondearse mal en PostgreSQL/Odoo;
        # usamos el inicio del día siguiente exclusivo vía <= fin_del_día a segundos.
        fin_local = datetime.combine(hasta, time(23, 59, 59)).replace(tzinfo=tz)
        inicio_utc = inicio_local.astimezone(timezone.utc).replace(tzinfo=None)
        fin_utc = fin_local.astimezone(timezone.utc).replace(tzinfo=None)
        # Datetimes nativos: Odoo 19 parsea mal algunos strings intermedios.
        return inicio_utc, fin_utc

    @api.model
    def _fe_dominio_base_ventas_fe(self):
        return [("move_type", "in", ["out_invoice", "out_refund"])]

    @api.model
    def _fe_dominio_envio_en_rango(self, fecha_desde_str=None, fecha_hasta_str=None):
        """Dominio FE por rango, con respaldo para documentos migrados sin fecha de envío.

        Regla:
        - Si hay ``l10n_cr_fe_fecha_envio``, se filtra por ese datetime.
        - Si falta ``l10n_cr_fe_fecha_envio``, se usa ``invoice_date`` o ``date``.
        - Si tampoco hay fecha de documento útil, se conserva ``write_date`` como último respaldo.
        """
        inicio, fin = self._fe_rango_datetime_envio_periodo(fecha_desde_str, fecha_hasta_str)
        desde, hasta = self._fe_normalizar_rango_fechas_dashboard(
            fecha_desde_str, fecha_hasta_str
        )
        return self._fe_dominio_base_ventas_fe() + [
            "|",
            "&",
            ("l10n_cr_fe_fecha_envio", ">=", inicio),
            ("l10n_cr_fe_fecha_envio", "<=", fin),
            "&",
            ("l10n_cr_fe_fecha_envio", "=", False),
            "|",
            "|",
            "&",
            ("invoice_date", ">=", desde),
            ("invoice_date", "<=", hasta),
            "&",
            ("date", ">=", desde),
            ("date", "<=", hasta),
            "&",
            ("write_date", ">=", inicio),
            ("write_date", "<=", fin),
        ]

    @api.model
    def _fe_contar_por_estado_envio_rango(self, fecha_desde_str=None, fecha_hasta_str=None):
        """Agrupa comprobantes del rango por estado FE (API _read_group Odoo 19)."""
        move_model = self.env["account.move"].sudo()
        dominio = self._fe_dominio_envio_en_rango(fecha_desde_str, fecha_hasta_str) + [
            ("l10n_cr_fe_estado", "in", list(_ESTADOS_FE_ENVIADO_DASHBOARD)),
        ]
        grupos = move_model._read_group(
            dominio,
            groupby=["l10n_cr_fe_estado"],
            aggregates=["__count"],
        )
        counts = {}
        for estado, cantidad in grupos:
            if estado:
                counts[estado] = cantidad
        return counts

    @api.model
    def obtener_kpis_dashboard_fecha(self, fecha_desde_str=None, fecha_hasta_str=None):
        """KPIs del panel por rango FE, priorizando fecha de envío y con respaldo de migración."""
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para ver el panel FE."))
        fecha_desde_str, fecha_hasta_str, _limit = self._fe_compat_args_rango_o_limite(
            fecha_desde_str, fecha_hasta_str, 50
        )
        counts = self._fe_contar_por_estado_envio_rango(fecha_desde_str, fecha_hasta_str)
        enviadas = sum(counts.values())
        aceptadas = (counts.get("aceptado") or 0) + (counts.get("aceptado_par") or 0)
        desde, hasta = self._fe_normalizar_rango_fechas_dashboard(
            fecha_desde_str, fecha_hasta_str
        )
        return {
            "enviadas_hoy": enviadas,
            "aceptadas_hoy": aceptadas,
            "contingencia": counts.get("contingencia") or 0,
            "rechazadas": counts.get("rechazado") or 0,
            "error": counts.get("error") or 0,
            "pendientes": (counts.get("enviado") or 0) + (counts.get("procesando") or 0),
            "tasa_aceptacion": round((aceptadas / enviadas) * 100) if enviadas else 0,
            "fecha_desde": str(desde),
            "fecha_hasta": str(hasta),
        }

    @api.model
    def _fe_etiqueta_tipo_comprobante(self, codigo):
        cod = (codigo or "").strip().zfill(2)[-2:]
        if not cod:
            return ""
        return (
            self.env["l10n_cr.codigo_catalogo_fe"].sudo().descripcion_por_clave_familia_y_codigo(
                "tipo_comprobante_fe",
                cod,
                cod,
            )
            or cod
        )

    @api.model
    def _fe_consecutivo_hacienda_desde_fila(self, fila):
        consecutivo = (fila.get("l10n_cr_fe_consecutivo") or "").strip()
        if consecutivo:
            return consecutivo
        clave = (fila.get("l10n_cr_fe_clave") or "").strip()
        if len(clave) == 50:
            return clave[21:41]
        return ""

    @api.model
    def _fe_clave_orden_consecutivo_dashboard(self, fila):
        """Clave de ordenación estable por consecutivo Hacienda (20 dígitos)."""
        consecutivo = self._fe_consecutivo_hacienda_desde_fila(fila)
        if consecutivo:
            return consecutivo
        return str(fila.get("id") or 0).zfill(20)

    @api.model
    def sincronizar_estados_hacienda_pendientes(self, limit=50):
        """Consulta API recepción para comprobantes enviado/procesando (panel y cron)."""
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para consultar estado en Hacienda."))
        return self.env["account.move"].sudo().action_fe_polling(limit=limit)

    @api.model
    def consultar_respuesta_hacienda_dashboard(self, move_id):
        """GET recepción/{clave} para un comprobante y devuelve datos para el modal."""
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para consultar estado en Hacienda."))
        move = self.env["account.move"].sudo().browse(move_id).exists()
        if not move:
            raise UserError(_("Comprobante no encontrado."))
        if not (move.l10n_cr_fe_clave or "").strip():
            raise UserError(_("No hay clave FE para consultar en Hacienda."))
        move.with_context(
            l10n_cr_fe_log_origen=_("Consulta manual (dashboard)"),
        )._l10n_cr_fe_consultar_estado_hacienda()
        return move.l10n_cr_fe_datos_respuesta_hacienda_panel()

    @api.model
    def _fe_puede_regenerar_pdf_dashboard(self, fila, move=None):
        move = move or self.env["account.move"].browse(fila.get("id")).exists()
        if not move:
            return False
        return move.state == "posted" and move.move_type in ("out_invoice", "out_refund")

    @api.model
    def _fe_puede_reintentar_correo_dashboard(self, fila, move=None):
        move = move or self.env["account.move"].browse(fila.get("id")).exists()
        if not move:
            return False
        estado_fe = (fila.get("l10n_cr_fe_estado") or move.l10n_cr_fe_estado or "").strip()
        if estado_fe in ("rechazado", "na", "en_cola", "pendiente", "contingencia"):
            return False
        if not (fila.get("l10n_cr_fe_clave") or move.l10n_cr_fe_clave or "").strip():
            return False
        estado_correo = (fila.get("l10n_cr_fe_correo_estado") or move.l10n_cr_fe_correo_estado or "na").strip()
        if estado_correo in ("omitido",):
            return False
        if not (move.partner_id.commercial_partner_id.email or "").strip():
            return False
        return estado_correo in ("pendiente", "espera", "error", "enviado", "na")

    @api.model
    def regenerar_pdf_dashboard(self, move_id):
        """Regenera el PDF de representación FE (mismo criterio que el formulario de factura)."""
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para operar comprobantes FE."))
        move = self.env["account.move"].sudo().browse(move_id).exists()
        if not move:
            raise UserError(_("Comprobante no encontrado."))
        if not self._fe_puede_regenerar_pdf_dashboard({}, move=move):
            raise UserError(_("Este documento no permite regenerar el PDF FE."))
        bytes_pdf = move._l10n_cr_fe_generar_bytes_pdf_representacion()
        move.l10n_cr_fe_guardar_pdf_representacion(bytes_pdf)
        return {
            "ok": True,
            "pdf_nombre": move.l10n_cr_fe_pdf_factura_electronica_nombre or "",
        }

    @api.model
    def reintentar_correo_dashboard(self, move_id):
        """Envía (o reenvía) el correo al cliente con PDF/XML FE."""
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para operar comprobantes FE."))
        move = self.env["account.move"].sudo().browse(move_id).exists()
        if not move:
            raise UserError(_("Comprobante no encontrado."))
        if not self._fe_puede_reintentar_correo_dashboard({}, move=move):
            raise UserError(
                _("No se puede enviar el correo: revise estado FE, clave y correo del cliente.")
            )
        if not move.l10n_cr_fe_pdf_factura_electronica:
            move._l10n_cr_fe_generar_y_guardar_pdf_tras_emision()
        resultado = move.with_context(
            l10n_cr_fe_log_origen=_("Dashboard comprobantes enviados"),
            l10n_cr_fe_correo_manual=True,
        )._l10n_cr_fe_enviar_correo_comprobante()
        return {
            "ok": bool(resultado.get("estado") == "enviado"),
            "correo_estado": resultado.get("estado") or move.l10n_cr_fe_correo_estado,
            "correo_mensaje": (resultado.get("mensaje") or move.l10n_cr_fe_correo_mensaje or "")[:500],
        }

    @api.model
    def _fe_mensaje_hacienda_corta_dashboard(self, fila):
        """Texto breve para tablas (sin JSON ni XML embebido)."""
        move = self.env["account.move"].browse(fila.get("id")).exists()
        if move:
            resumen = (move._l10n_cr_fe_resumen_mensaje_hacienda_corto() or "").strip()
            if resumen and not resumen.startswith("{") and "respuesta-xml" not in resumen:
                if len(resumen) <= 120:
                    return resumen
            estado = fila.get("l10n_cr_fe_estado") or move.l10n_cr_fe_estado
            return self._fe_respuesta_hacienda_corta_dashboard(
                {"l10n_cr_fe_estado": estado, "l10n_cr_fe_mensaje_hacienda": ""}
            )
        return self._fe_respuesta_hacienda_corta_dashboard(fila)

    @api.model
    def _fe_puede_consultar_hacienda_dashboard(self, fila):
        clave = (fila.get("l10n_cr_fe_clave") or "").strip()
        if not clave:
            return False
        estado = (fila.get("l10n_cr_fe_estado") or "").strip()
        return estado in (
            "rechazado",
            "enviado",
            "procesando",
            "aceptado",
            "aceptado_par",
            "contingencia",
            "error",
        )

    @api.model
    def _fe_puede_reemitir_prueba_dashboard(self, fila):
        move = self.env["account.move"].browse(fila.get("id")).exists()
        if not move:
            return False
        return (
            move.l10n_cr_fe_estado == "rechazado"
            and move.company_id.l10n_cr_fe_ambiente == "staging"
            and move.state == "posted"
            and move.payment_state == "paid"
        )

    @api.model
    def preparar_reemision_prueba_dashboard(self, move_id):
        """Ambiente pruebas: limpia el intento rechazado y permite nueva emisión."""
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para reprocesar comprobantes FE."))
        move = self.env["account.move"].sudo().browse(move_id).exists()
        if not move:
            raise UserError(_("Comprobante no encontrado."))
        move.action_l10n_cr_fe_preparar_reemision_prueba()
        return {"ok": True, "name": move.name or ""}

    @api.model
    def _fe_puede_reintentar_emision_dashboard(self, fila, move=None):
        """Reintento manual a Hacienda (mismas reglas que el formulario de factura)."""
        move = move or self.env["account.move"].browse(fila.get("id")).exists()
        return bool(move) and move._l10n_cr_fe_puede_reintentar_envio_manual()

    @api.model
    def _fe_puede_generar_nota_credito_dashboard(self, fila, move=None):
        """Permite generar NC solo desde facturas de venta aceptadas por Hacienda."""
        move = move or self.env["account.move"].browse(fila.get("id")).exists()
        if not move:
            return False
        estado_fe = (fila.get("l10n_cr_fe_estado") or move.l10n_cr_fe_estado or "").strip()
        return (
            move.state == "posted"
            and move.move_type == "out_invoice"
            and estado_fe in ("aceptado", "aceptado_par")
            and move._l10n_cr_fe_puede_crear_nota_credito_desde_factura()
        )

    @api.model
    def generar_nota_credito_dashboard(self, move_id):
        """Abre la factura en Contabilidad para crear la NC con Información de referencia (Notas 9/10)."""
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para operar comprobantes FE."))
        move = self.env["account.move"].sudo().browse(move_id).exists()
        if not move:
            raise UserError(_("Comprobante no encontrado."))
        if not self._fe_puede_generar_nota_credito_dashboard({}, move=move):
            raise UserError(
                _(
                    "Solo puede generar Nota de Crédito desde facturas de cliente "
                    "aceptadas por Hacienda."
                )
            )
        action = move.get_formview_action()
        action["target"] = "current"
        return action

    @api.model
    def _fe_respuesta_hacienda_corta_dashboard(self, fila):
        """Etiqueta breve para la columna Respuesta Hacienda (sin JSON/XML)."""
        mapa = {
            "aceptado": _("Aceptado"),
            "aceptado_par": _("Aceptado parcial"),
            "rechazado": _("Rechazado"),
            "procesando": _("Procesando"),
            "enviado": _("Enviado"),
            "contingencia": _("Contingencia"),
            "error": _("Error"),
        }
        estado = (fila.get("l10n_cr_fe_estado") or "").strip()
        if estado in mapa:
            return mapa[estado]
        mensaje = (fila.get("l10n_cr_fe_mensaje_hacienda") or "").strip()
        if mensaje and not mensaje.startswith("{") and "respuesta-xml" not in mensaje:
            if len(mensaje) <= 120:
                return mensaje.split("\n")[0].strip()
        return mapa.get(estado) or _("Sin respuesta")

    @api.model
    def _fe_fecha_respuesta_hacienda_dashboard(self, fila):
        """Fecha de aceptación/rechazo Hacienda; para registros viejos usa write_date como aproximación."""
        fecha = fila.get("l10n_cr_fe_fecha_respuesta_hacienda")
        if fecha:
            return fecha
        estado = (fila.get("l10n_cr_fe_estado") or "").strip()
        if estado in ("aceptado", "aceptado_par", "rechazado"):
            return fila.get("write_date") or False
        return False

    @api.model
    def _fe_totales_resumen_desde_xml_envio(self, xml_texto):
        """Extrae totales del bloque ResumenFactura desde XML de envío."""
        salida = {f"resumen_{tag.lower()}": 0.0 for tag in _TAGS_TOTALES_RESUMEN_FE}
        texto = (xml_texto or "").strip()
        if not texto:
            return salida
        try:
            raiz = ET.fromstring(texto.encode("utf-8"))
        except Exception:
            return salida

        encontrados = {}
        for nodo in raiz.iter():
            nombre = (nodo.tag or "").split("}", 1)[-1]
            if nombre in _TAGS_TOTALES_RESUMEN_FE and nombre not in encontrados:
                valor = (nodo.text or "").strip()
                if not valor:
                    continue
                try:
                    encontrados[nombre] = float(Decimal(valor))
                except (InvalidOperation, ValueError, TypeError):
                    continue
        for tag in _TAGS_TOTALES_RESUMEN_FE:
            salida[f"resumen_{tag.lower()}"] = encontrados.get(tag, 0.0)
        return salida

    @api.model
    def _fe_payload_comprobante_enviado_dashboard(self, fila):
        moneda = fila.get("currency_id")
        mensaje = (fila.get("l10n_cr_fe_mensaje_hacienda") or "").strip()
        xml_resp = (fila.get("l10n_cr_fe_xml_respuesta") or "").strip()
        xml_envio = (fila.get("l10n_cr_fe_xml_envio") or "").strip()
        consecutivo = self._fe_consecutivo_hacienda_desde_fila(fila)
        tipo_codigo = (fila.get("l10n_cr_fe_tipo_comprobante") or "").strip()
        move = self.env["account.move"].browse(fila.get("id")).exists()
        estado = fila.get("l10n_cr_fe_estado") or "na"
        error_hacienda = estado == "rechazado"
        error_sistema = estado == "error"
        contiene_error = bool(error_hacienda or error_sistema)
        enviado_ok = bool(
            not contiene_error and estado in ("enviado", "procesando", "aceptado", "aceptado_par", "contingencia")
        )
        resumen_totales = self._fe_totales_resumen_desde_xml_envio(xml_envio)
        return {
            "id": fila.get("id"),
            "name": fila.get("name") or "",
            "partner_id": fila.get("partner_id"),
            "amount_total": fila.get("amount_total") or 0.0,
            "currency_id": moneda,
            "l10n_cr_fe_estado": estado,
            "l10n_cr_fe_tipo_comprobante": tipo_codigo,
            "l10n_cr_fe_tipo_comprobante_label": self._fe_etiqueta_tipo_comprobante(tipo_codigo),
            "l10n_cr_fe_fecha_envio": fila.get("l10n_cr_fe_fecha_envio") or False,
            "invoice_date": fila.get("invoice_date") or fila.get("date") or False,
            "create_date": fila.get("create_date") or False,
            "l10n_cr_fe_fecha_respuesta_hacienda": self._fe_fecha_respuesta_hacienda_dashboard(
                fila
            ),
            "l10n_cr_fe_consecutivo": consecutivo,
            "l10n_cr_fe_clave": (fila.get("l10n_cr_fe_clave") or "").strip(),
            "l10n_cr_fe_mensaje_hacienda": mensaje,
            "respuesta_hacienda_corta": self._fe_respuesta_hacienda_corta_dashboard(fila),
            "puede_reintentar_emision": self._fe_puede_reintentar_emision_dashboard(fila, move=move),
            "puede_generar_nc": self._fe_puede_generar_nota_credito_dashboard(fila, move=move),
            "puede_regenerar_pdf": self._fe_puede_regenerar_pdf_dashboard(fila, move=move),
            "puede_reintentar_correo": self._fe_puede_reintentar_correo_dashboard(fila, move=move),
            "correo_estado": fila.get("l10n_cr_fe_correo_estado") or "na",
            "correo_etiqueta": self._fe_etiqueta_correo_dashboard(
                fila.get("l10n_cr_fe_correo_estado"),
                fila.get("l10n_cr_fe_correo_mensaje"),
            ),
            "correo_mensaje": (fila.get("l10n_cr_fe_correo_mensaje") or "").strip(),
            "tiene_xml_respuesta": bool(xml_resp),
            "tiene_archivos_fe": bool(
                consecutivo
                or (fila.get("l10n_cr_fe_clave") or "").strip()
                or (fila.get("l10n_cr_fe_xml_envio") or "").strip()
                or fila.get("l10n_cr_fe_pdf_factura_electronica")
                or xml_resp
            ),
            "contiene_error": contiene_error,
            "error_hacienda": error_hacienda,
            "error_sistema": error_sistema,
            "enviado_ok": enviado_ok,
            **resumen_totales,
        }

    @api.model
    def obtener_ultimos_enviados_dashboard(
        self, fecha_desde_str=None, fecha_hasta_str=None, limit=50, sincronizar_hacienda=False
    ):
        """Comprobantes enviados a Hacienda dentro del rango de fechas seleccionado."""
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para ver comprobantes enviados."))
        fecha_desde_str, fecha_hasta_str, limit = self._fe_compat_args_rango_o_limite(
            fecha_desde_str, fecha_hasta_str, limit
        )
        if sincronizar_hacienda:
            self.sincronizar_estados_hacienda_pendientes(limit=50)
        move_model = self.env["account.move"].sudo()
        campos = [
            "name",
            "partner_id",
            "amount_total",
            "currency_id",
            "l10n_cr_fe_estado",
            "l10n_cr_fe_tipo_comprobante",
            "l10n_cr_fe_fecha_envio",
            "l10n_cr_fe_fecha_respuesta_hacienda",
            "invoice_date",
            "date",
            "create_date",
            "write_date",
            "l10n_cr_fe_consecutivo",
            "l10n_cr_fe_clave",
            "l10n_cr_fe_mensaje_hacienda",
            "l10n_cr_fe_xml_respuesta",
            "l10n_cr_fe_xml_envio",
            "l10n_cr_fe_pdf_factura_electronica",
            "l10n_cr_fe_correo_estado",
            "l10n_cr_fe_correo_mensaje",
        ]
        dominio_rango = self._fe_dominio_envio_en_rango(
            fecha_desde_str, fecha_hasta_str
        ) + [
            ("l10n_cr_fe_estado", "in", list(_ESTADOS_FE_ENVIADO_DASHBOARD)),
        ]
        filas = move_model.search_read(
            dominio_rango,
            campos,
            limit=limit,
            order="l10n_cr_fe_fecha_envio desc, id desc",
        )
        desde, hasta = self._fe_normalizar_rango_fechas_dashboard(
            fecha_desde_str, fecha_hasta_str
        )
        return {
            "fecha_desde": str(desde),
            "fecha_hasta": str(hasta),
            "sin_resultados_en_rango": not bool(filas),
            # Alias legacy del cliente OWL que aún lee esta clave.
            "usando_todos_los_envios": False,
            "items": [self._fe_payload_comprobante_enviado_dashboard(f) for f in filas],
        }

    @api.model
    def obtener_registro_envios_dashboard(self, fecha_desde_str=None, fecha_hasta_str=None, limit=300):
        """Registro FE por rango de envío, con respaldo para datos migrados.

        Si un documento no trae ``l10n_cr_fe_fecha_envio``, se incluye por
        ``invoice_date``/``date`` y, como última opción, ``write_date``.
        """
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para ver el registro de envíos FE."))
        fecha_desde_str, fecha_hasta_str, limit = self._fe_compat_args_rango_o_limite(
            fecha_desde_str, fecha_hasta_str, limit
        )
        move_model = self.env["account.move"].sudo()
        dominio = self._fe_dominio_envio_en_rango(fecha_desde_str, fecha_hasta_str) + [
            ("l10n_cr_fe_estado", "!=", "na"),
        ]
        campos = [
            "name",
            "partner_id",
            "amount_total",
            "currency_id",
            "l10n_cr_fe_estado",
            "l10n_cr_fe_tipo_comprobante",
            "l10n_cr_fe_fecha_envio",
            "l10n_cr_fe_fecha_respuesta_hacienda",
            "invoice_date",
            "date",
            "create_date",
            "write_date",
            "l10n_cr_fe_consecutivo",
            "l10n_cr_fe_clave",
            "l10n_cr_fe_mensaje_hacienda",
            "l10n_cr_fe_xml_respuesta",
            "l10n_cr_fe_xml_envio",
            "l10n_cr_fe_pdf_factura_electronica",
            "l10n_cr_fe_correo_estado",
            "l10n_cr_fe_correo_mensaje",
        ]
        filas = move_model.search_read(
            dominio,
            campos,
            limit=limit,
            order="l10n_cr_fe_fecha_envio desc, write_date desc, id desc",
        )
        desde, hasta = self._fe_normalizar_rango_fechas_dashboard(fecha_desde_str, fecha_hasta_str)
        return {
            "fecha_desde": str(desde),
            "fecha_hasta": str(hasta),
            "total": len(filas),
            "items": [self._fe_payload_comprobante_enviado_dashboard(f) for f in filas],
        }

    @api.model
    def obtener_registro_recepciones_dashboard(self, fecha_desde_str=None, fecha_hasta_str=None, limit=300):
        """Registro de recepciones FE desde ``fe.reception`` por rango de fechas."""
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para ver el registro de recepciones FE."))
        if "fe.reception" not in self.env:
            return {"fecha_desde": "", "fecha_hasta": "", "total": 0, "items": []}
        fecha_desde_str, fecha_hasta_str, limit = self._fe_compat_args_rango_o_limite(
            fecha_desde_str, fecha_hasta_str, limit
        )
        recepcion_model = self.env["fe.reception"].sudo()
        inicio, fin = self._fe_rango_datetime_envio_periodo(fecha_desde_str, fecha_hasta_str)
        filas = recepcion_model.search_read(
            [
                ("fecha_recepcion", ">=", inicio),
                ("fecha_recepcion", "<=", fin),
            ],
            [
                "clave",
                "tipo_comprobante",
                "estado",
                "canal_origen",
                "partner_id",
                "emisor_nombre",
                "total_comprobante",
                "codigo_moneda",
                "fecha_recepcion",
                "fecha_respuesta",
                "mensaje_respuesta",
                "consecutivo_receptor",
                "respuesta_enviada",
            ],
            limit=limit,
            order="fecha_recepcion desc, id desc",
        )
        items = []
        for fila in filas:
            partner = fila.get("partner_id")
            partner_display = partner if isinstance(partner, list) else [False, fila.get("emisor_nombre") or "—"]
            items.append(
                {
                    "id": fila.get("id"),
                    "name": fila.get("clave") or "",
                    "clave": fila.get("clave") or "",
                    "tipo_comprobante": fila.get("tipo_comprobante") or "",
                    "partner_id": partner_display,
                    "emisor_nombre": fila.get("emisor_nombre") or "",
                    "estado": fila.get("estado") or "",
                    "canal_origen": fila.get("canal_origen") or "",
                    "amount_total": fila.get("total_comprobante") or 0.0,
                    "currency_code": fila.get("codigo_moneda") or "CRC",
                    "fecha_recepcion": fila.get("fecha_recepcion") or False,
                    "fecha_respuesta": fila.get("fecha_respuesta") or False,
                    "mensaje_respuesta": (fila.get("mensaje_respuesta") or "").strip(),
                    "consecutivo_receptor": fila.get("consecutivo_receptor") or "",
                    "respuesta_enviada": fila.get("respuesta_enviada") or "",
                }
            )
        desde, hasta = self._fe_normalizar_rango_fechas_dashboard(fecha_desde_str, fecha_hasta_str)
        return {
            "fecha_desde": str(desde),
            "fecha_hasta": str(hasta),
            "total": len(items),
            "items": items,
        }

    @api.model
    def _fe_etiqueta_correo_dashboard(self, estado, mensaje=""):
        from odoo.addons.ae360_fe.models.account_move import _ESTADOS_CORREO_FE

        mapa = dict(_ESTADOS_CORREO_FE)
        etiqueta = mapa.get(estado or "na", estado or "—")
        resumen = (mensaje or "").strip()
        if resumen and len(resumen) > 80:
            resumen = resumen[:77] + "..."
        if resumen and estado in ("error", "espera", "pendiente"):
            return f"{etiqueta}: {resumen}"
        return etiqueta

    @api.model
    def _fe_payload_item_cola_dashboard(self, fila):
        """Serializa una factura para tablas Colas / Errores del panel."""
        moneda = fila.get("currency_id")
        estado = fila.get("l10n_cr_fe_estado") or "na"
        clave_raw = fila.get("l10n_cr_fe_clave")
        consecutivo_raw = fila.get("l10n_cr_fe_consecutivo")
        clave = (clave_raw or "").strip() if isinstance(clave_raw, str) else (clave_raw or "")
        consecutivo = (
            (consecutivo_raw or "").strip() if isinstance(consecutivo_raw, str) else (consecutivo_raw or "")
        )
        move = self.env["account.move"].browse(fila.get("id")).exists()
        puede_enviar = bool(move) and move._l10n_cr_fe_puede_reintentar_envio_manual()
        puede_devolver = bool(move) and move._l10n_cr_fe_puede_devolver_a_cola()
        return {
            "move_id": fila.get("id"),
            "name": fila.get("name") or "",
            "partner": (fila.get("partner_id") or ["", ""])[1]
            if isinstance(fila.get("partner_id"), list)
            else "",
            "estado": estado,
            "clave": clave,
            "consecutivo": consecutivo,
            "fecha": fila.get("invoice_date") or "",
            "actualizado": fila.get("write_date") or "",
            "monto": fila.get("amount_total") or 0.0,
            "moneda": moneda[1] if isinstance(moneda, list) and len(moneda) > 1 else "",
            "mensaje": self._fe_mensaje_hacienda_corta_dashboard(fila),
            "correo_estado": fila.get("l10n_cr_fe_correo_estado") or "na",
            "correo_etiqueta": self._fe_etiqueta_correo_dashboard(
                fila.get("l10n_cr_fe_correo_estado"),
                fila.get("l10n_cr_fe_correo_mensaje"),
            ),
            "correo_mensaje": (fila.get("l10n_cr_fe_correo_mensaje") or "").strip(),
            "puede_enviar_manual": puede_enviar,
            "puede_consultar_hacienda": self._fe_puede_consultar_hacienda_dashboard(fila),
            "puede_reemitir_prueba": self._fe_puede_reemitir_prueba_dashboard(fila),
            "puede_devolver_cola": puede_devolver,
            "tiene_archivos_fe": bool(
                move
                and (
                    clave
                    or (move.l10n_cr_fe_xml_envio or "").strip()
                    or move.l10n_cr_fe_pdf_factura_electronica
                    or (move.l10n_cr_fe_xml_respuesta or "").strip()
                )
            ),
        }

    @api.model
    def obtener_errores_dashboard(self):
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para ver errores FE."))
        move_model = self.env["account.move"].sudo()
        dominio_errores = move_model._l10n_cr_fe_dominio_errores_hacienda_panel()
        total_rechazados = move_model.search_count(dominio_errores)
        filas = move_model.search_read(
            dominio_errores,
            [
                "name",
                "partner_id",
                "l10n_cr_fe_estado",
                "l10n_cr_fe_clave",
                "l10n_cr_fe_consecutivo",
                "l10n_cr_fe_mensaje_hacienda",
                "l10n_cr_fe_fecha_envio",
                "l10n_cr_fe_correo_estado",
                "l10n_cr_fe_correo_mensaje",
                "invoice_date",
            ],
            limit=25,
            order="l10n_cr_fe_consecutivo desc, id desc",
        )
        salida_filas = []
        for fila in filas:
            payload = self._fe_payload_item_cola_dashboard(fila)
            payload["fecha_envio"] = fila.get("l10n_cr_fe_fecha_envio") or fila.get("invoice_date") or ""
            salida_filas.append(payload)

        desde = fields.Datetime.now() - timedelta(days=7)
        recientes = move_model.search_read(
            dominio_errores + [("write_date", ">=", desde)],
            ["id", "l10n_cr_fe_estado", "l10n_cr_fe_mensaje_hacienda", "l10n_cr_fe_xml_respuesta"],
            limit=500,
            order="write_date desc",
        )
        contador = Counter()
        for fila in recientes:
            mensaje = self._fe_mensaje_hacienda_corta_dashboard(fila)
            estado = fila.get("l10n_cr_fe_estado") or "na"
            contador[(mensaje, estado)] += 1
        resumen = [
            {"mensaje": mensaje, "estado": estado, "cantidad": cantidad}
            for (mensaje, estado), cantidad in contador.most_common(10)
        ]
        return {"filas": salida_filas, "resumen": resumen, "total": total_rechazados}

    @api.model
    def obtener_colas_dashboard(self):
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para ver colas FE."))
        move_model = self.env["account.move"].sudo()
        move_model._l10n_cr_fe_mantenimiento_colas_dashboard()
        dominio_base = [("move_type", "in", ["out_invoice", "out_refund"])]
        dominio_sin_envio = move_model._l10n_cr_fe_dominio_ventas_pagadas_sin_envio()

        # Odoo 19: usar _read_group (read_group está deprecado y ensucia el log con traceback).
        conteos_por_estado = {
            estado: int(cantidad or 0)
            for estado, cantidad in move_model._read_group(
                dominio_base,
                groupby=["l10n_cr_fe_estado"],
                aggregates=["__count"],
            )
            if estado
        }

        def contar(estado):
            return int(conteos_por_estado.get(estado, 0))

        pendiente_sin_envio = move_model.search_count(dominio_sin_envio)
        ids_sin_envio = move_model.search(
            dominio_sin_envio, order="write_date desc, id desc", limit=200
        ).ids
        ids_en_tramite = move_model.search(
            dominio_base + [("l10n_cr_fe_estado", "in", list(_ESTADOS_FE_EN_TRAMITE_COLA))],
            order="write_date desc, id desc",
            limit=200,
        ).ids
        # Priorizar envíos recientes en trámite; luego pendientes de envío.
        ids_items = list(dict.fromkeys(ids_en_tramite + ids_sin_envio))[:400]
        en_cola_items = move_model.search_read(
            [("id", "in", ids_items)] if ids_items else [("id", "=", 0)],
            [
                "name",
                "partner_id",
                "l10n_cr_fe_estado",
                "l10n_cr_fe_clave",
                "l10n_cr_fe_consecutivo",
                "l10n_cr_fe_mensaje_hacienda",
                "invoice_date",
                "write_date",
                "amount_total",
                "currency_id",
                "l10n_cr_fe_correo_estado",
                "l10n_cr_fe_correo_mensaje",
            ],
            limit=100,
            order="write_date desc, id desc",
        )
        items = [self._fe_payload_item_cola_dashboard(fila) for fila in en_cola_items]
        compania = self.env.company
        cron_emision = self.env.ref(
            "ae360_fe.cron_fe_emitir_ventas_pagadas_pendientes",
            raise_if_not_found=False,
        )
        intervalo_texto = ""
        cron_activo = False
        cron_proxima = False
        if cron_emision:
            cron_activo = bool(cron_emision.active)
            numero = cron_emision.interval_number or 0
            tipo = cron_emision.interval_type or "minutes"
            if tipo == "minutes":
                intervalo_texto = _("%s minutos") % numero if numero != 1 else _("1 minuto")
            elif tipo == "hours":
                intervalo_texto = _("%s horas") % numero
            else:
                intervalo_texto = _("%(n)s %(t)s") % {"n": numero, "t": tipo}
            cron_proxima = cron_emision.nextcall or False
        return {
            "pendiente": pendiente_sin_envio,
            "en_cola": contar("en_cola"),
            "enviado": contar("enviado"),
            "procesando": contar("procesando"),
            "contingencia": contar("contingencia"),
            "error": contar("error"),
            "items": items,
            "cron_emision": {
                "activo": cron_activo,
                "intervalo_texto": intervalo_texto,
                "proxima_ejecucion": fields.Datetime.to_string(cron_proxima) if cron_proxima else "",
                "intervalo_min": int(compania.l10n_cr_fe_cron_emision_intervalo_min or 15),
                "lote_max": int(compania.l10n_cr_fe_cron_emision_lote or 10),
                "correo_auto": bool(compania.l10n_cr_fe_correo_auto_tras_emision),
                "correo_intervalo_seg": int(compania.l10n_cr_fe_correo_intervalo_seg or 45),
            },
        }

    @api.model
    def procesar_cola_pendientes_dashboard(self, move_ids=None):
        """Envío manual desde el panel Colas (todos los pendientes o ids seleccionados)."""
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para procesar la cola FE."))
        move_model = self.env["account.move"].sudo()
        if move_ids:
            facturas = move_model.browse(move_ids).exists()
        else:
            facturas = move_model.search(
                move_model._l10n_cr_fe_dominio_ventas_pagadas_sin_envio(),
                limit=move_model._l10n_cr_fe_limite_lote_cron_emision(),
                order="id asc",
            )
        if not facturas:
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Facturación electrónica"),
                    "message": _("No hay documentos pendientes de envío."),
                    "type": "info",
                    "sticky": False,
                },
            }
        return facturas.action_l10n_cr_fe_encolar_y_enviar()

    @api.model
    def obtener_consecutivos_dashboard(self):
        """Sucursales, cajas y preview del consecutivo Hacienda de 20 dígitos."""
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para ver consecutivos FE."))
        compania = self.env.company
        if compania not in self.env.companies:
            raise AccessError(_("La compañía activa no está permitida para su usuario."))
        return self._datos_consecutivos_dashboard(compania)

    def _datos_consecutivos_dashboard(self, compania):
        from odoo.addons.ae360_fe.cr_fe_services.xml_core.key_generator import (
            armar_consecutivo,
            formatear_consecutivo_visual,
        )

        compania.sudo()._l10n_cr_fe_asegurar_secuencias_basicas()
        catalogo = self.env["l10n_cr.codigo_catalogo_fe"]
        filas = []
        cajas = (
            self.env["l10n_cr.fe.caja"]
            .sudo()
            .search([("company_id", "=", compania.id)])
        )
        for caja in cajas:
            sucursal = caja.sucursal_id
            for tipo in compania._L10N_CR_FE_TIPOS_SECUENCIA:
                seq = compania.sudo()._l10n_cr_fe_get_or_create_sequence(tipo, caja=caja)
                number_next = int(
                    getattr(seq, "number_next_actual", None) or seq.number_next or 1
                )
                crudo = armar_consecutivo(sucursal.numero, caja.numero, tipo, number_next)
                nombre_tipo = catalogo.descripcion_por_clave_familia_y_codigo(
                    "tipo_comprobante_fe",
                    tipo,
                    seq.name or tipo,
                )
                filas.append(
                    {
                        "id": seq.id,
                        "sucursal_numero": int(sucursal.numero or 0),
                        "caja_id": caja.id,
                        "caja_numero": int(caja.numero or 0),
                        "name": nombre_tipo,
                        "tipo": tipo,
                        "number_next": number_next,
                        "consecutivo_visual": formatear_consecutivo_visual(crudo),
                    }
                )
        listas = self._listas_sucursales_cajas_panel(compania)
        return {
            "filas": filas,
            "sucursales": listas["sucursales"],
            "cajas": listas["cajas"],
            "default_sucursal_id": compania.l10n_cr_fe_sucursal_id.id
            if compania.l10n_cr_fe_sucursal_id
            else False,
            "default_caja_id": compania.l10n_cr_fe_caja_id.id
            if compania.l10n_cr_fe_caja_id
            else False,
        }

    def _compania_panel_consecutivos(self):
        if not self._usuario_puede_panel_fe():
            raise AccessError(_("No tiene permiso para gestionar consecutivos FE."))
        compania = self.env.company
        if compania not in self.env.companies:
            raise AccessError(_("La compañía activa no está permitida para su usuario."))
        return compania

    @api.model
    def guardar_consecutivo_dashboard(self, sequence_id, number_next):
        """Actualiza el próximo número de una secuencia FE de la compañía activa."""
        compania = self._compania_panel_consecutivos()
        try:
            siguiente = int(number_next)
        except (TypeError, ValueError) as exc:
            raise UserError(_("El próximo consecutivo debe ser un número entero.")) from exc
        if siguiente < 1:
            raise UserError(_("El próximo consecutivo debe ser mayor o igual a 1."))
        secuencia = self.env["ir.sequence"].sudo().browse(int(sequence_id or 0)).exists()
        if (
            not secuencia
            or secuencia.company_id != compania
            or not (secuencia.code or "").startswith("fe.")
        ):
            raise AccessError(_("La secuencia FE no pertenece a la compañía activa."))
        secuencia.number_next_actual = siguiente
        return self._datos_consecutivos_dashboard(compania)

    @api.model
    def crear_sucursal_dashboard(self, nombre, numero):
        compania = self._compania_panel_consecutivos()
        try:
            n_suc = int(numero)
        except (TypeError, ValueError) as exc:
            raise UserError(_("El número de sucursal debe ser un entero entre 1 y 999.")) from exc
        sucursal = self.env["l10n_cr.fe.sucursal"].sudo().create(
            {
                "company_id": compania.id,
                "name": (nombre or "").strip() or _("Sucursal"),
                "numero": n_suc,
            }
        )
        if not compania.l10n_cr_fe_sucursal_id:
            compania.sudo().write({"l10n_cr_fe_sucursal_id": sucursal.id})
        if not sucursal.caja_ids:
            caja = self.env["l10n_cr.fe.caja"].sudo().create(
                {
                    "sucursal_id": sucursal.id,
                    "name": _("Caja 1"),
                    "numero": 1,
                }
            )
            if not compania.l10n_cr_fe_caja_id:
                compania.sudo().write(
                    {
                        "l10n_cr_fe_sucursal_id": sucursal.id,
                        "l10n_cr_fe_caja_id": caja.id,
                    }
                )
        return self._datos_consecutivos_dashboard(compania)

    @api.model
    def guardar_sucursal_dashboard(self, sucursal_id, nombre, numero):
        """Edita nombre y número Hacienda (3 dígitos) de una sucursal."""
        compania = self._compania_panel_consecutivos()
        sucursal = self.env["l10n_cr.fe.sucursal"].sudo().browse(int(sucursal_id or 0)).exists()
        if not sucursal or sucursal.company_id != compania:
            raise UserError(_("La sucursal no pertenece a la compañía activa."))
        try:
            n_suc = int(numero)
        except (TypeError, ValueError) as exc:
            raise UserError(_("El número de sucursal debe ser un entero entre 1 y 999.")) from exc
        sucursal.write(
            {
                "name": (nombre or "").strip() or sucursal.name,
                "numero": n_suc,
            }
        )
        return self._datos_consecutivos_dashboard(compania)

    @api.model
    def guardar_caja_dashboard(self, caja_id, nombre, numero):
        """Edita nombre y número Hacienda (5 dígitos) de una caja/terminal."""
        compania = self._compania_panel_consecutivos()
        caja = self.env["l10n_cr.fe.caja"].sudo().browse(int(caja_id or 0)).exists()
        if not caja or caja.company_id != compania:
            raise UserError(_("La caja no pertenece a la compañía activa."))
        try:
            n_caja = int(numero)
        except (TypeError, ValueError) as exc:
            raise UserError(_("El número de caja debe ser un entero entre 1 y 99999.")) from exc
        caja.write(
            {
                "name": (nombre or "").strip() or caja.name,
                "numero": n_caja,
            }
        )
        return self._datos_consecutivos_dashboard(compania)

    @api.model
    def crear_caja_dashboard(self, sucursal_id, nombre, numero):
        compania = self._compania_panel_consecutivos()
        sucursal = self.env["l10n_cr.fe.sucursal"].sudo().browse(int(sucursal_id or 0)).exists()
        if not sucursal or sucursal.company_id != compania:
            raise UserError(_("La sucursal no pertenece a la compañía activa."))
        try:
            n_caja = int(numero)
        except (TypeError, ValueError) as exc:
            raise UserError(_("El número de caja debe ser un entero entre 1 y 99999.")) from exc
        caja = self.env["l10n_cr.fe.caja"].sudo().create(
            {
                "sucursal_id": sucursal.id,
                "name": (nombre or "").strip() or _("Caja"),
                "numero": n_caja,
            }
        )
        if not compania.l10n_cr_fe_caja_id:
            compania.sudo().write(
                {
                    "l10n_cr_fe_sucursal_id": sucursal.id,
                    "l10n_cr_fe_caja_id": caja.id,
                }
            )
        return self._datos_consecutivos_dashboard(compania)

    @api.model
    def archivar_sucursal_dashboard(self, sucursal_id):
        compania = self._compania_panel_consecutivos()
        sucursal = self.env["l10n_cr.fe.sucursal"].sudo().browse(int(sucursal_id or 0)).exists()
        if not sucursal or sucursal.company_id != compania:
            raise UserError(_("La sucursal no pertenece a la compañía activa."))
        sucursal.action_archivar_si_no_es_default()
        return self._datos_consecutivos_dashboard(compania)

    @api.model
    def archivar_caja_dashboard(self, caja_id):
        compania = self._compania_panel_consecutivos()
        caja = self.env["l10n_cr.fe.caja"].sudo().browse(int(caja_id or 0)).exists()
        if not caja or caja.company_id != compania:
            raise UserError(_("La caja no pertenece a la compañía activa."))
        caja.action_archivar_si_no_es_default()
        return self._datos_consecutivos_dashboard(compania)

    @api.model
    def marcar_default_sucursal_caja_dashboard(self, sucursal_id=None, caja_id=None):
        compania = self._compania_panel_consecutivos()
        valores = {}
        if caja_id:
            caja = self.env["l10n_cr.fe.caja"].sudo().browse(int(caja_id)).exists()
            if not caja or caja.company_id != compania:
                raise UserError(_("La caja no pertenece a la compañía activa."))
            valores["l10n_cr_fe_caja_id"] = caja.id
            valores["l10n_cr_fe_sucursal_id"] = caja.sucursal_id.id
        elif sucursal_id:
            sucursal = self.env["l10n_cr.fe.sucursal"].sudo().browse(int(sucursal_id)).exists()
            if not sucursal or sucursal.company_id != compania:
                raise UserError(_("La sucursal no pertenece a la compañía activa."))
            valores["l10n_cr_fe_sucursal_id"] = sucursal.id
            caja_actual = compania.l10n_cr_fe_caja_id
            if not caja_actual or caja_actual.sucursal_id != sucursal:
                primera = self.env["l10n_cr.fe.caja"].sudo().search(
                    [("sucursal_id", "=", sucursal.id)],
                    limit=1,
                )
                valores["l10n_cr_fe_caja_id"] = primera.id if primera else False
        if valores:
            compania.sudo().write(valores)
        return self._datos_consecutivos_dashboard(compania)
