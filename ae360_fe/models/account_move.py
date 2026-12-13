# -*- coding: utf-8 -*-
"""Campos y ganchos mínimos de FE en facturas (lógica de envío en otras ramas)."""

import base64
import json
import logging
import re
from functools import partial

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

_RE_FE_LOG_SEPARADOR = re.compile(r"\n\n—{20,}\n\n")
_RE_FE_LOG_CABECERA = re.compile(
    r"^===\s*(.+?)\s*—\s*([^=]+?)\s*===(?:\s*\[([^\]]+)\])?\s*$"
)
_RE_FE_LOG_LINEA_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\s{2,}")

_logger = logging.getLogger(__name__)

# Estados internos AE360 (no son catálogo publicado de Hacienda para el XML).
_ESTADOS_FE = [
    ("na", "No aplica"),
    ("pendiente", "Pendiente"),
    ("en_cola", "En cola"),
    ("enviado", "Enviado"),
    ("procesando", "Procesando"),
    ("aceptado", "Aceptado"),
    ("aceptado_par", "Aceptado parcial"),
    ("rechazado", "Rechazado"),
    ("contingencia", "Contingencia"),
    ("error", "Error"),
]

# Emisión automática: no volver a enviar si ya hay envío en curso o aceptado.
_ESTADOS_FE_BLOQUEAN_EMISION = frozenset(
    {"aceptado", "aceptado_par", "enviado", "procesando", "rechazado"}
)
# Reintento manual: no si Hacienda aceptó o rechazó (el comprobante enviado pierde validez).
_ESTADOS_FE_BLOQUEAN_REINTENTO = frozenset({"aceptado", "aceptado_par", "rechazado"})

_ESTADOS_CORREO_FE = [
    ("na", "No aplica"),
    ("pendiente", "Correo pendiente"),
    ("espera", "En espera (límite SMTP)"),
    ("enviado", "Correo enviado"),
    ("error", "Error de correo"),
    ("sin_correo", "Sin correo cliente"),
    ("omitido", "Correo omitido"),
]

_SITUACIONES_COMPROBANTE_FE = [
    ("1", "Normal"),
    ("2", "Contingencia"),
    ("3", "Sin internet"),
]
_SITUACIONES_FORZADAS_GLOBALES = frozenset({"2", "3"})


class AccountMove(models.Model):
    _inherit = "account.move"

    @api.model
    def _selection_l10n_cr_tipo_transaccion(self):
        """Solo registros del catálogo Odoo «l10n_cr.tipo_transaccion_fe» (Nota 22)."""
        Catalogo = self.env["l10n_cr.tipo_transaccion_fe"]
        filas = Catalogo.search([("activo", "=", True)], order="codigo")
        return [(fila.codigo, f"{fila.codigo} – {fila.descripcion}") for fila in filas]

    @api.model
    def _selection_l10n_cr_condicion_venta(self):
        return self.env["l10n_cr.codigo_catalogo_fe"].tuplas_selection_por_clave_familia(
            "nota5_condicion_venta"
        )

    @api.model
    def _selection_l10n_cr_medio_pago(self):
        return self.env["l10n_cr.codigo_catalogo_fe"].tuplas_selection_por_clave_familia("medio_pago")

    @api.model
    def _selection_l10n_cr_codigo_referencia(self):
        return self.env["l10n_cr.codigo_catalogo_fe"].tuplas_selection_por_clave_familia(
            "nota9_codigo_referencia"
        )

    @api.model
    def _selection_l10n_cr_tipo_doc_referencia(self):
        return self.env["l10n_cr.codigo_catalogo_fe"].tuplas_selection_por_clave_familia(
            "nota10_tipo_doc_referencia"
        )

    @api.model
    def _selection_l10n_cr_tipo_exoneracion(self):
        return self.env["l10n_cr.codigo_catalogo_fe"].tuplas_selection_por_clave_familia(
            "nota10_1_tipo_doc_exoneracion"
        )

    @api.model
    def _selection_l10n_cr_institucion_exoneracion(self):
        return self.env["l10n_cr.codigo_catalogo_fe"].tuplas_selection_por_clave_familia(
            "nota23_institucion_exoneracion"
        )

    @api.model
    def _default_l10n_cr_fe_situacion_manual(self):
        global_company = (self.env.company.l10n_cr_fe_situacion_comprobante_global or "").strip()
        return global_company if global_company in dict(_SITUACIONES_COMPROBANTE_FE) else "1"

    l10n_cr_fe_estado = fields.Selection(
        _ESTADOS_FE,
        string="Estado FE",
        default="na",
        copy=False,
        tracking=True,
    )
    l10n_cr_fe_clave = fields.Char(
        string="Clave numérica",
        copy=False,
        tracking=True,
    )
    l10n_cr_fe_consecutivo = fields.Char(
        string="Consecutivo",
        copy=False,
    )
    l10n_cr_fe_sucursal_id = fields.Many2one(
        comodel_name="l10n_cr.fe.sucursal",
        string="Sucursal FE",
        check_company=True,
        copy=False,
        default=lambda self: self.env.company.l10n_cr_fe_sucursal_id,
        domain="[('company_id', '=', company_id)]",
        help="Sucursal Hacienda (3 dígitos del consecutivo). Por defecto la de la compañía.",
    )
    l10n_cr_fe_caja_id = fields.Many2one(
        comodel_name="l10n_cr.fe.caja",
        string="Caja FE",
        check_company=True,
        copy=False,
        default=lambda self: self.env.company.l10n_cr_fe_caja_id,
        domain="[('sucursal_id', '=', l10n_cr_fe_sucursal_id)]",
        help="Caja/terminal Hacienda (5 dígitos del consecutivo). Por defecto la de la compañía.",
    )
    l10n_cr_fe_mensaje_hacienda = fields.Text(
        string="Mensaje de Hacienda",
        copy=False,
    )
    l10n_cr_fe_mensaje_resumen = fields.Char(
        string="Mensaje FE",
        compute="_compute_l10n_cr_fe_mensaje_resumen",
        groups="account.group_account_invoice",
    )
    l10n_cr_fe_mostrar_detalle_respuesta = fields.Boolean(
        string="Mostrar detalle respuesta FE",
        compute="_compute_l10n_cr_fe_mensaje_resumen",
        groups="account.group_account_invoice",
    )
    l10n_cr_fe_xml_envio = fields.Text(
        string="XML de envío (FE)",
        copy=False,
        groups="account.group_account_invoice",
        help="XML firmado o enviado a Hacienda (texto UTF-8 almacenado en base de datos).",
    )
    l10n_cr_fe_xml_respuesta = fields.Text(
        string="XML de respuesta (FE)",
        copy=False,
        groups="account.group_account_invoice",
        help="XML de respuesta de Hacienda u otro mensaje asociado al envío.",
    )
    l10n_cr_fe_pdf_factura_electronica = fields.Binary(
        string="PDF representación FE",
        copy=False,
        attachment=False,
        groups="account.group_account_invoice",
        help="Misma representación PDF que el envío por correo (informe por defecto de la factura).",
    )
    l10n_cr_fe_pdf_factura_electronica_nombre = fields.Char(
        string="Nombre archivo PDF FE",
        copy=False,
        groups="account.group_account_invoice",
    )
    l10n_cr_fe_log_ultimo_envio = fields.Text(
        string="Log último envío FE",
        copy=False,
        groups="account.group_account_invoice",
        help="Resumen del último intento de emisión (pasos, éxito o error). Se sobrescribe en cada envío.",
    )
    l10n_cr_fe_log_creacion_xml = fields.Text(
        string="Log creación XML FE",
        copy=False,
        groups="account.group_account_invoice",
    )
    l10n_cr_fe_log_envio_hacienda = fields.Text(
        string="Log envíos a Hacienda FE",
        copy=False,
        groups="account.group_account_invoice",
        help="Historial de intentos de envío (cada intento separado con fecha).",
    )
    l10n_cr_fe_log_consulta_hacienda = fields.Text(
        string="Log consultas Hacienda FE",
        copy=False,
        groups="account.group_account_invoice",
    )
    l10n_cr_fe_log_correo = fields.Text(
        string="Historial log correo FE",
        copy=False,
        groups="account.group_account_invoice",
        help="Historial de intentos de envío de correo al cliente (cada evento con fecha).",
    )
    l10n_cr_fe_xml_envio_legible = fields.Text(
        string="XML envío (formateado)",
        compute="_compute_l10n_cr_fe_vistas_legibles",
        groups="account.group_account_invoice",
    )
    l10n_cr_fe_xml_respuesta_legible = fields.Text(
        string="Respuesta Hacienda (formateada)",
        compute="_compute_l10n_cr_fe_vistas_legibles",
        groups="account.group_account_invoice",
    )
    l10n_cr_fe_respuesta_hacienda_html = fields.Html(
        string="Interpretación respuesta Hacienda",
        compute="_compute_l10n_cr_fe_vistas_legibles",
        sanitize=False,
        groups="account.group_account_invoice",
    )
    l10n_cr_fe_tiene_contenido_respuesta = fields.Boolean(
        string="Tiene respuesta Hacienda",
        compute="_compute_l10n_cr_fe_vistas_legibles",
        groups="account.group_account_invoice",
    )
    l10n_cr_fe_fecha_envio = fields.Datetime(
        string="Fecha de envío",
        copy=False,
    )
    l10n_cr_fe_fecha_respuesta_hacienda = fields.Datetime(
        string="Fecha respuesta Hacienda",
        copy=False,
        help="Momento en que Hacienda devolvió un estado final (aceptado, parcial o rechazado).",
    )
    l10n_cr_fe_correo_estado = fields.Selection(
        _ESTADOS_CORREO_FE,
        string="Estado correo FE",
        default="na",
        copy=False,
        tracking=True,
    )
    l10n_cr_fe_correo_mensaje = fields.Char(
        string="Mensaje correo FE",
        copy=False,
        help="Último mensaje del estado de envío de correo al cliente.",
    )
    l10n_cr_fe_correo_fecha = fields.Datetime(
        string="Fecha envío correo FE",
        copy=False,
    )
    l10n_cr_fe_tipo_comprobante = fields.Char(
        string="Tipo comprobante",
        compute="_compute_l10n_cr_fe_tipo_comprobante",
        store=True,
    )
    l10n_cr_fe_factura_cobrada = fields.Boolean(
        string="Cobrada para emisión FE",
        compute="_compute_l10n_cr_fe_factura_cobrada",
        help="Factura de venta cobrada al 100% (paid o in_payment sin saldo).",
    )
    l10n_cr_fe_etiqueta_estado_documentos = fields.Char(
        string="Documentos FE guardados",
        compute="_compute_l10n_cr_fe_etiqueta_estado_documentos",
        groups="account.group_account_invoice",
    )
    l10n_cr_condicion_venta = fields.Selection(
        selection="_selection_l10n_cr_condicion_venta",
        string="Condición de venta (FE)",
        default="01",
        help="Catálogo en Odoo: «Códigos catálogo FE» → familia nota5_condicion_venta (Nota 5).",
    )
    l10n_cr_tipo_transaccion = fields.Selection(
        selection="_selection_l10n_cr_tipo_transaccion",
        string="Tipo de transacción (FE)",
        default="01",
        help="Catálogo en Odoo: «Tipos de transacción (Nota 22)» (modelo l10n_cr.tipo_transaccion_fe).",
    )
    l10n_cr_medio_pago = fields.Selection(
        selection="_selection_l10n_cr_medio_pago",
        string="Medio de pago (FE)",
        default="01",
        help="Catálogo en Odoo: «Códigos catálogo FE» → familia medio_pago.",
    )
    l10n_cr_fe_situacion_comprobante_manual = fields.Selection(
        _SITUACIONES_COMPROBANTE_FE,
        string="Situación comprobante (manual FE)",
        default=_default_l10n_cr_fe_situacion_manual,
    )
    l10n_cr_fe_situacion_comprobante = fields.Selection(
        _SITUACIONES_COMPROBANTE_FE,
        string="Situación comprobante (FE)",
        compute="_compute_l10n_cr_fe_situacion_comprobante",
        inverse="_inverse_l10n_cr_fe_situacion_comprobante",
        store=True,
        help=(
            "Define el dígito de situación en la clave numérica (posición 42): "
            "1 Normal, 2 Contingencia, 3 Sin internet."
        ),
    )
    l10n_cr_fe_situacion_forzada = fields.Boolean(
        string="Situación FE forzada",
        compute="_compute_l10n_cr_fe_situacion_forzada",
        store=False,
    )
    l10n_cr_codigo_referencia = fields.Selection(
        selection="_selection_l10n_cr_codigo_referencia",
        string="Código de referencia (FE)",
        help="Catálogo en Odoo: «Códigos catálogo FE» → familia nota9_codigo_referencia (Nota 9).",
    )
    l10n_cr_tipo_doc_referencia = fields.Selection(
        selection="_selection_l10n_cr_tipo_doc_referencia",
        string="Tipo documento referenciado (FE)",
        default="01",
        help="Catálogo en Odoo: «Códigos catálogo FE» → familia nota10_tipo_doc_referencia (Nota 10).",
    )
    l10n_cr_tipo_exoneracion = fields.Selection(
        selection="_selection_l10n_cr_tipo_exoneracion",
        string="Tipo doc. exoneración (FE)",
        help="Catálogo en Odoo: «Códigos catálogo FE» → familia nota10_1_tipo_doc_exoneracion (Nota 10.1).",
    )
    l10n_cr_num_doc_exoneracion = fields.Char(
        string="Número doc. exoneración (FE)",
        help="Número del documento de exoneración o autorización emitido por la institución.",
    )
    l10n_cr_porcentaje_exoneracion = fields.Float(
        string="% exoneración (FE)",
        digits=(5, 2),
        help="Porcentaje de exoneración aplicado sobre el IVA de la línea.",
    )
    l10n_cr_institucion_exoneracion = fields.Selection(
        selection="_selection_l10n_cr_institucion_exoneracion",
        string="Institución exoneración (FE)",
        help="Catálogo en Odoo: «Códigos catálogo FE» → familia nota23_institucion_exoneracion (Nota 23).",
    )
    l10n_cr_fe_ref_numero = fields.Char(
        string="Número referencia (XML)",
        compute="_compute_l10n_cr_fe_datos_referencia",
        groups="account.group_account_invoice",
        help="Clave FE o consecutivo del documento referenciado (InformacionReferencia/Numero).",
    )
    l10n_cr_fe_ref_fecha = fields.Date(
        string="Fecha referencia (XML)",
        compute="_compute_l10n_cr_fe_datos_referencia",
        groups="account.group_account_invoice",
        help="Fecha de emisión del documento referenciado (InformacionReferencia/FechaEmisionIR).",
    )

    @api.depends(
        "move_type",
        "reversed_entry_id",
        "reversed_entry_id.l10n_cr_fe_clave",
        "reversed_entry_id.l10n_cr_fe_consecutivo",
        "reversed_entry_id.name",
        "reversed_entry_id.invoice_date",
        "reversed_entry_id.date",
    )
    def _compute_l10n_cr_fe_datos_referencia(self):
        for movimiento in self:
            origen = (
                movimiento.reversed_entry_id
                if movimiento.move_type in ("out_refund", "in_refund")
                else movimiento.env["account.move"]
            )
            if origen:
                movimiento.l10n_cr_fe_ref_numero = (
                    (origen.l10n_cr_fe_clave or "").strip()
                    or (origen.l10n_cr_fe_consecutivo or "").strip()
                    or (origen.name or "").strip()
                )
                movimiento.l10n_cr_fe_ref_fecha = origen.invoice_date or origen.date
            else:
                movimiento.l10n_cr_fe_ref_numero = False
                movimiento.l10n_cr_fe_ref_fecha = False

    @api.depends(
        "company_id",
        "company_id.l10n_cr_fe_situacion_comprobante_global",
        "l10n_cr_fe_situacion_comprobante_manual",
    )
    def _compute_l10n_cr_fe_situacion_comprobante(self):
        valid_situaciones = dict(_SITUACIONES_COMPROBANTE_FE)
        for movimiento in self:
            global_company = (movimiento.company_id.l10n_cr_fe_situacion_comprobante_global or "").strip()
            forzada = global_company in _SITUACIONES_FORZADAS_GLOBALES
            if forzada:
                movimiento.l10n_cr_fe_situacion_comprobante = global_company
                continue
            manual = (movimiento.l10n_cr_fe_situacion_comprobante_manual or "").strip()
            fallback = global_company if global_company in valid_situaciones else "1"
            movimiento.l10n_cr_fe_situacion_comprobante = manual if manual in valid_situaciones else fallback

    @api.depends(
        "company_id",
        "company_id.l10n_cr_fe_situacion_comprobante_global",
    )
    def _compute_l10n_cr_fe_situacion_forzada(self):
        for movimiento in self:
            global_company = (movimiento.company_id.l10n_cr_fe_situacion_comprobante_global or "").strip()
            movimiento.l10n_cr_fe_situacion_forzada = global_company in _SITUACIONES_FORZADAS_GLOBALES

    def _inverse_l10n_cr_fe_situacion_comprobante(self):
        valid_situaciones = dict(_SITUACIONES_COMPROBANTE_FE)
        for movimiento in self:
            global_company = (movimiento.company_id.l10n_cr_fe_situacion_comprobante_global or "").strip()
            if global_company in _SITUACIONES_FORZADAS_GLOBALES:
                movimiento.l10n_cr_fe_situacion_comprobante_manual = global_company
                continue
            situacion = (movimiento.l10n_cr_fe_situacion_comprobante or "").strip()
            movimiento.l10n_cr_fe_situacion_comprobante_manual = (
                situacion if situacion in valid_situaciones else "1"
            )

    @api.depends("move_type", "partner_id", "partner_id.l10n_cr_cedula_tipo")
    def _compute_l10n_cr_fe_tipo_comprobante(self):
        Partner = self.env["res.partner"]
        for movimiento in self:
            debit_origin = getattr(movimiento, "debit_origin_id", self.env["account.move"])
            movimiento.l10n_cr_fe_tipo_comprobante = Partner.l10n_cr_fe_resolver_tipo_comprobante_venta(
                movimiento.move_type,
                movimiento.partner_id,
                tiene_nota_debito=bool(debit_origin),
            )

    @api.depends("move_type", "state", "payment_state", "amount_residual", "currency_id")
    def _compute_l10n_cr_fe_factura_cobrada(self):
        for movimiento in self:
            movimiento.l10n_cr_fe_factura_cobrada = movimiento._l10n_cr_fe_factura_cobrada_para_emision()

    @api.depends(
        "l10n_cr_fe_pdf_factura_electronica",
        "l10n_cr_fe_xml_envio",
        "l10n_cr_fe_xml_respuesta",
    )
    def _compute_l10n_cr_fe_etiqueta_estado_documentos(self):
        for movimiento in self:
            partes = []
            if movimiento.l10n_cr_fe_pdf_factura_electronica:
                partes.append(_("PDF (correo)"))
            if movimiento.l10n_cr_fe_xml_envio:
                partes.append(_("XML envío"))
            if movimiento.l10n_cr_fe_xml_respuesta:
                partes.append(_("Respuesta Hacienda"))
            movimiento.l10n_cr_fe_etiqueta_estado_documentos = (
                " · ".join(partes) if partes else _("Aún sin documentos FE")
            )

    @api.depends(
        "l10n_cr_fe_estado",
        "l10n_cr_fe_mensaje_hacienda",
        "l10n_cr_fe_xml_respuesta",
    )
    def _compute_l10n_cr_fe_mensaje_resumen(self):
        for movimiento in self:
            etiqueta_estado = dict(_ESTADOS_FE).get(movimiento.l10n_cr_fe_estado or "", "")
            detalle = movimiento._l10n_cr_fe_detalle_resumen_factura()
            if detalle and etiqueta_estado and detalle.lower() != etiqueta_estado.lower():
                texto = f"{etiqueta_estado}: {detalle}"
            elif detalle:
                texto = detalle
            else:
                texto = etiqueta_estado
            movimiento.l10n_cr_fe_mensaje_resumen = (texto or "")[:1000]
            tiene_xml = bool((movimiento.l10n_cr_fe_xml_respuesta or "").strip())
            mensaje_raw = (movimiento.l10n_cr_fe_mensaje_hacienda or "").strip()
            movimiento.l10n_cr_fe_mostrar_detalle_respuesta = bool(
                tiene_xml
                or (mensaje_raw and (mensaje_raw.startswith("{") or len(mensaje_raw) > 200))
                or detalle
            )

    def _l10n_cr_fe_detalle_resumen_factura(self):
        """Texto breve para el formulario de factura (sin JSON ni base64)."""
        self.ensure_one()
        texto_xml = (self.l10n_cr_fe_xml_respuesta or "").strip()
        if texto_xml:
            bloques = [b.strip() for b in texto_xml.split("\n\n---\n\n") if b.strip()] or [texto_xml]
            xml_raw = self._l10n_cr_fe_extraer_xml_desde_bloques_respuesta(bloques)
            if xml_raw:
                filas = self._l10n_cr_fe_filas_interpretacion_mensaje_hacienda_xml(xml_raw)
                primer_error = self._l10n_cr_fe_valor_primer_error_desde_filas(filas)
                if primer_error:
                    return primer_error[:800]
                for fila in filas:
                    if fila.get("campo") == _("Código mensaje"):
                        return (fila.get("valor") or "")[:200]
        mensaje = (self.l10n_cr_fe_mensaje_hacienda or "").strip()
        if mensaje.startswith("{") or "respuesta-xml" in mensaje:
            return self._l10n_cr_fe_resumen_mensaje_hacienda_corto()[:800]
        if mensaje:
            return self._l10n_cr_fe_normalizar_texto_hacienda(mensaje.split("\n")[0])[:800]
        return ""

    def action_l10n_cr_fe_ver_detalle_respuesta_hacienda(self):
        self.ensure_one()
        wizard = self.env["l10n.cr.fe.detalle.respuesta.wizard"].create({"move_id": self.id})
        return {
            "type": "ir.actions.act_window",
            "name": _("Detalle respuesta FE"),
            "res_model": "l10n.cr.fe.detalle.respuesta.wizard",
            "res_id": wizard.id,
            "view_mode": "form",
            "target": "new",
            "context": {"dialog_size": "extra-large"},
        }

    @api.depends(
        "l10n_cr_fe_xml_envio",
        "l10n_cr_fe_xml_respuesta",
        "l10n_cr_fe_mensaje_hacienda",
        "l10n_cr_fe_estado",
    )
    def _compute_l10n_cr_fe_vistas_legibles(self):
        from markupsafe import escape

        for movimiento in self:
            envio_raw = (movimiento.l10n_cr_fe_xml_envio or "").strip()
            movimiento.l10n_cr_fe_xml_envio_legible = (
                movimiento.l10n_cr_fe_formatear_xml(envio_raw) if envio_raw else ""
            )
            datos = movimiento.l10n_cr_fe_datos_respuesta_hacienda_panel()
            movimiento.l10n_cr_fe_xml_respuesta_legible = (
                datos.get("texto_respuesta_formateado")
                or datos.get("texto_respuesta")
                or ""
            )
            filas = datos.get("filas") or []
            if filas:
                filas_html = "".join(
                    "<tr>"
                    f'<th scope="row">{escape(str(fila.get("campo") or ""))}</th>'
                    f'<td>{escape(str(fila.get("valor") or "")).replace(chr(10), "<br/>")}</td>'
                    "</tr>"
                    for fila in filas
                )
                movimiento.l10n_cr_fe_respuesta_hacienda_html = (
                    '<table class="table table-sm table-striped o_fe_respuesta_hacienda_grid">'
                    f"<tbody>{filas_html}</tbody></table>"
                )
            else:
                movimiento.l10n_cr_fe_respuesta_hacienda_html = ""
            movimiento.l10n_cr_fe_tiene_contenido_respuesta = bool(
                movimiento.l10n_cr_fe_xml_respuesta_legible
                or movimiento.l10n_cr_fe_respuesta_hacienda_html
                or (movimiento.l10n_cr_fe_xml_respuesta or "").strip()
                or (movimiento.l10n_cr_fe_mensaje_hacienda or "").strip()
            )

    @api.model
    def _l10n_cr_fe_dominio_ventas_pagadas_sin_envio(self):
        """Ventas listas para envío FE (facturas pagadas o NC registradas con referencia)."""
        return self._l10n_cr_fe_dominio_listos_para_emision()

    @api.model
    def _l10n_cr_fe_dominio_errores_hacienda_panel(self):
        """Solo comprobantes ya enviados y rechazados por Hacienda (no fallos locales)."""
        return [
            ("move_type", "in", ["out_invoice", "out_refund"]),
            ("l10n_cr_fe_estado", "=", "rechazado"),
        ]

    @api.model
    def _l10n_cr_fe_normalizar_errores_previos_a_pendiente(self):
        """Antiguos «error» sin clave FE → vuelven a pendiente (fallo antes de Hacienda)."""
        erroneos = self.search(
            [
                ("move_type", "in", ["out_invoice", "out_refund"]),
                ("l10n_cr_fe_estado", "=", "error"),
                ("l10n_cr_fe_clave", "=", False),
            ]
        )
        if erroneos:
            erroneos.write({"l10n_cr_fe_estado": "pendiente"})
        return len(erroneos)

    @api.model
    def _l10n_cr_fe_mantenimiento_colas_dashboard(self):
        """Normaliza colas FE como máximo cada 5 min (evita bloquear el panel)."""
        param = self.env["ir.config_parameter"].sudo()
        ahora = fields.Datetime.now()
        ultimo = param.get_param("ae360_fe.last_mantenimiento_colas_dashboard")
        if ultimo:
            try:
                ultimo_dt = fields.Datetime.from_string(ultimo)
                if (ahora - ultimo_dt).total_seconds() < 300:
                    return 0
            except (TypeError, ValueError):
                pass
        total = self._l10n_cr_fe_normalizar_errores_previos_a_pendiente()
        total += self._l10n_cr_fe_recuperar_en_cola_estancados()
        param.set_param(
            "ae360_fe.last_mantenimiento_colas_dashboard",
            fields.Datetime.to_string(ahora),
        )
        return total

    @api.model
    def _l10n_cr_fe_recuperar_en_cola_estancados(self):
        """Libera documentos atascados en «en_cola» sin envío real a Hacienda."""
        estancados = self.search(
            [
                ("move_type", "in", ["out_invoice", "out_refund"]),
                ("l10n_cr_fe_estado", "=", "en_cola"),
                ("l10n_cr_fe_fecha_envio", "=", False),
            ]
        )
        if estancados:
            estancados.write({"l10n_cr_fe_estado": "pendiente"})
        return len(estancados)

    @api.model
    def _l10n_cr_fe_contexto_emision_lote(self, origen=None):
        """Contexto para cron/cola: no bloquear el siguiente con espera síncrona."""
        ctx = dict(
            self.env.context,
            l10n_cr_fe_emision_lote=True,
        )
        if origen:
            ctx["l10n_cr_fe_log_origen"] = origen
        return ctx

    def _l10n_cr_fe_registrar_fallo_previo_envio(self, mensaje):
        """Validación/XML/firma local: no va a Errores; queda pendiente con el mensaje."""
        self.ensure_one()
        texto = (mensaje or "").strip()
        self.write(
            {
                "l10n_cr_fe_estado": "pendiente",
                "l10n_cr_fe_mensaje_hacienda": texto[:10000] if texto else "",
            }
        )

    def _l10n_cr_fe_log_timestamp_str(self):
        """Marca de tiempo localizada para líneas de log FE."""
        self.ensure_one()
        ahora = fields.Datetime.context_timestamp(self, fields.Datetime.now())
        return fields.Datetime.to_string(ahora)

    def _l10n_cr_fe_normalizar_texto_log(self, texto):
        """Asegura fecha y hora en cada línea al mostrar logs legacy en el panel."""
        self.ensure_one()
        bruto = (texto or "").strip()
        if not bruto:
            return ""
        bloques_norm = []
        for bloque in _RE_FE_LOG_SEPARADOR.split(bruto):
            bloque = (bloque or "").strip()
            if not bloque:
                continue
            lineas_out = []
            fecha_bloque = ""
            for raw in bloque.split("\n"):
                linea = raw.rstrip()
                if not linea.strip():
                    continue
                m_cab = _RE_FE_LOG_CABECERA.match(linea.strip())
                if m_cab:
                    fecha_bloque = (m_cab.group(2) or "").strip()
                    lineas_out.append(linea)
                    continue
                if _RE_FE_LOG_LINEA_FECHA.match(linea):
                    lineas_out.append(linea)
                    continue
                marca = fecha_bloque or self._l10n_cr_fe_log_timestamp_str()
                lineas_out.append(f"{marca}  {linea}")
            if lineas_out:
                bloques_norm.append("\n".join(lineas_out))
        if not bloques_norm:
            return "\n".join(self._l10n_cr_fe_lineas_log_con_fecha(bruto.split("\n")))
        separador = "\n\n" + ("—" * 52) + "\n\n"
        return separador.join(bloques_norm)

    def _l10n_cr_fe_lineas_log_con_fecha(self, lineas):
        """Prefija cada línea con fecha y hora (marca independiente por línea)."""
        resultado = []
        for linea in lineas or []:
            texto = (linea if isinstance(linea, str) else str(linea or "")).strip()
            if not texto:
                continue
            if texto.startswith("==="):
                resultado.append(texto)
            elif _RE_FE_LOG_LINEA_FECHA.match(texto):
                resultado.append(texto)
            else:
                marca = self._l10n_cr_fe_log_timestamp_str()
                resultado.append(f"{marca}  {texto}")
        return resultado

    def _l10n_cr_fe_append_log_campo(self, nombre_campo, titulo_bloque, lineas, origen=None):
        """Añade un bloque al log indicado (no sobrescribe intentos anteriores)."""
        self.ensure_one()
        if nombre_campo not in self._fields:
            return
        titulo = (titulo_bloque or _("Evento FE")).strip()
        origen_txt = (origen or "").strip()
        marca = self._l10n_cr_fe_log_timestamp_str()
        cabecera = f"=== {titulo} — {marca} ==="
        if origen_txt:
            cabecera += f"  [{origen_txt}]"
        cuerpo = self._l10n_cr_fe_lineas_log_con_fecha(lineas)
        bloque = "\n".join([cabecera] + cuerpo)
        previo = (getattr(self, nombre_campo) or "").strip()
        separador = "\n\n" + ("—" * 52) + "\n\n"
        nuevo = f"{previo}{separador}{bloque}" if previo else bloque
        self.write({nombre_campo: nuevo[:50000]})

    def _l10n_cr_fe_log_paso_creacion_xml(self, mensaje, origen=None):
        """Registra un paso del armado/firma del XML (una línea con fecha)."""
        self.ensure_one()
        self._l10n_cr_fe_append_log_campo(
            "l10n_cr_fe_log_creacion_xml",
            _("Creación / firma XML"),
            [mensaje],
            origen=origen,
        )

    def _l10n_cr_fe_log_consulta_hacienda_evento(self, lineas, origen=None):
        self.ensure_one()
        self._l10n_cr_fe_append_log_campo(
            "l10n_cr_fe_log_consulta_hacienda",
            _("Consulta estado Hacienda"),
            lineas,
            origen=origen,
        )

    def _l10n_cr_fe_log_correo_evento(self, lineas, origen=None):
        self.ensure_one()
        self._l10n_cr_fe_append_log_campo(
            "l10n_cr_fe_log_correo",
            _("Correo al cliente"),
            lineas,
            origen=origen,
        )

    def _l10n_cr_fe_logs_panel_datos(self):
        """Textos de logs para el modal de documentos del dashboard."""
        self.ensure_one()
        envio = (self.l10n_cr_fe_log_envio_hacienda or "").strip()
        if not envio and (self.l10n_cr_fe_log_ultimo_envio or "").strip():
            envio = self.l10n_cr_fe_log_ultimo_envio
        correo_extra = []
        if (self.l10n_cr_fe_correo_estado or "").strip():
            correo_extra.append(
                _("Estado actual correo: %(estado)s — %(msg)s")
                % {
                    "estado": self.l10n_cr_fe_correo_estado,
                    "msg": (self.l10n_cr_fe_correo_mensaje or "")[:500],
                }
            )
        if self.l10n_cr_fe_correo_fecha:
            correo_extra.append(
                _("Último envío correo: %s") % self.l10n_cr_fe_correo_fecha
            )
        log_correo = (self.l10n_cr_fe_log_correo or "").strip()
        if correo_extra:
            extra_con_fecha = self._l10n_cr_fe_lineas_log_con_fecha(correo_extra)
            if log_correo:
                log_correo = log_correo + "\n\n" + "\n".join(extra_con_fecha)
            else:
                log_correo = "\n".join(extra_con_fecha)
        return {
            "creacion_xml": self._l10n_cr_fe_normalizar_texto_log(
                self.l10n_cr_fe_log_creacion_xml or ""
            ),
            "envio_hacienda": self._l10n_cr_fe_normalizar_texto_log(envio),
            "consulta_hacienda": self._l10n_cr_fe_normalizar_texto_log(
                self.l10n_cr_fe_log_consulta_hacienda or ""
            ),
            "correo": self._l10n_cr_fe_normalizar_texto_log(log_correo),
        }

    def _l10n_cr_fe_lineas_pasos_log_finales(self, pasos, ids_paso=None):
        """Una línea por paso (último estado), con fecha y hora del instante del paso."""
        self.ensure_one()
        estado_etiqueta = {
            "ok": _("OK"),
            "error": _("Error"),
            "running": _("En curso"),
            "pending": _("Pendiente"),
            "omitido": _("Omitido"),
        }
        por_id = {}
        orden_ids = []
        for paso in pasos or []:
            if not isinstance(paso, dict):
                continue
            pid = (paso.get("id") or "").strip()
            if ids_paso is not None and pid not in ids_paso:
                continue
            if not pid:
                continue
            if pid not in por_id:
                orden_ids.append(pid)
            por_id[pid] = paso
        lineas = []
        for pid in orden_ids:
            paso = por_id[pid]
            etiqueta = (paso.get("label") or paso.get("id") or "").strip()
            est = estado_etiqueta.get(paso.get("state"), paso.get("state") or "")
            detalle = (paso.get("message") or "").strip()
            texto = f"[{est}] {etiqueta}"
            if detalle:
                texto = f"{texto}: {detalle}"
            marca = (paso.get("at") or "").strip() or self._l10n_cr_fe_log_timestamp_str()
            lineas.append(f"{marca}  {texto}")
        return lineas

    def _l10n_cr_fe_log_creacion_xml_desde_pasos(self, pasos, origen=None):
        """Registra pasos de construcción, validación y firma del XML."""
        self.ensure_one()
        ids_creacion = {"xml", "xsd", "firmar", "xsd_firmado"}
        lineas = self._l10n_cr_fe_lineas_pasos_log_finales(pasos, ids_creacion)
        if not lineas:
            return
        self._l10n_cr_fe_append_log_campo(
            "l10n_cr_fe_log_creacion_xml",
            _("Creación y firma del XML"),
            lineas,
            origen=origen,
        )

    def _l10n_cr_fe_persistir_log_ultimo_envio(self, resultado, origen=None):
        """Guarda en la factura el log legible del último intento de emisión."""
        self.ensure_one()
        if not isinstance(resultado, dict):
            return
        titulo_origen = (origen or _("Emisión FE")).strip()
        ahora = fields.Datetime.context_timestamp(self, fields.Datetime.now())
        lineas = [
            _("=== %(titulo)s — %(fecha)s ===")
            % {
                "titulo": titulo_origen,
                "fecha": fields.Datetime.to_string(ahora),
            },
            _("Documento: %(name)s") % {"name": self.display_name},
        ]
        clave = (resultado.get("clave") or self.l10n_cr_fe_clave or "").strip()
        consecutivo = (resultado.get("consecutivo") or self.l10n_cr_fe_consecutivo or "").strip()
        if clave:
            lineas.append(_("Clave: %s") % clave)
        if consecutivo:
            lineas.append(_("Consecutivo: %s") % consecutivo)
        estado = (resultado.get("estado_final") or self.l10n_cr_fe_estado or "").strip()
        if estado:
            lineas.append(_("Estado FE final: %s") % estado)
        exito = bool(resultado.get("success"))
        lineas.append(_("Resultado: %s") % (_("Éxito") if exito else _("Fallo")))
        mensaje_error = (resultado.get("mensaje_error") or "").strip()
        if mensaje_error:
            lineas.append(_("Error: %s") % mensaje_error)
        elif (self.l10n_cr_fe_mensaje_hacienda or "").strip():
            lineas.append(_("Mensaje Hacienda: %s") % (self.l10n_cr_fe_mensaje_hacienda or "")[:2000])

        pasos_emit = resultado.get("pasos") or []
        lineas_pasos = self._l10n_cr_fe_lineas_pasos_log_finales(pasos_emit)
        if lineas_pasos:
            lineas.append("")
            lineas.append(_("Pasos:"))
            lineas.extend(self._l10n_cr_fe_lineas_log_con_fecha(lineas_pasos))

        self._l10n_cr_fe_log_creacion_xml_desde_pasos(pasos_emit, origen=titulo_origen)
        texto = "\n".join(self._l10n_cr_fe_lineas_log_con_fecha(lineas))[:50000]
        self.write({"l10n_cr_fe_log_ultimo_envio": texto})
        lineas_envio = lineas[1:]
        self._l10n_cr_fe_append_log_campo(
            "l10n_cr_fe_log_envio_hacienda",
            _("Intento de envío a Hacienda"),
            lineas_envio,
            origen=titulo_origen,
        )

    def _l10n_cr_fe_sin_envio_hacienda(self):
        """True si no se llegó a persistir XML de envío a Hacienda."""
        self.ensure_one()
        return not (self.l10n_cr_fe_xml_envio or "").strip()

    @api.model
    def _l10n_cr_fe_m2o_vals_cambia(self, vals, nombre_campo, registro):
        if nombre_campo not in vals:
            return False
        valor = vals.get(nombre_campo)
        if valor in (False, None, "", 0):
            nuevo_id = False
        elif isinstance(valor, int):
            nuevo_id = valor
        elif isinstance(valor, models.BaseModel):
            nuevo_id = valor.id or False
        else:
            nuevo_id = int(valor) if str(valor).isdigit() else False
        actual_id = registro.id if registro else False
        return nuevo_id != actual_id

    def _l10n_cr_fe_resolver_sucursal_caja(self):
        """Sucursal y caja Hacienda del comprobante, o las predeterminadas de la compañía."""
        self.ensure_one()
        company = self.company_id.sudo()
        company._l10n_cr_fe_asegurar_sucursal_caja_default()
        sucursal = self.l10n_cr_fe_sucursal_id or company.l10n_cr_fe_sucursal_id
        caja = self.l10n_cr_fe_caja_id or company.l10n_cr_fe_caja_id
        if caja and sucursal and caja.sucursal_id != sucursal:
            sucursal = caja.sucursal_id
        if not sucursal or not caja:
            raise UserError(
                _(
                    "Configure una sucursal y una caja FE en la pestaña Consecutivos "
                    "antes de emitir el comprobante."
                )
            )
        if self.l10n_cr_fe_sucursal_id != sucursal or self.l10n_cr_fe_caja_id != caja:
            super(AccountMove, self).write(
                {
                    "l10n_cr_fe_sucursal_id": sucursal.id,
                    "l10n_cr_fe_caja_id": caja.id,
                }
            )
        return sucursal, caja

    @api.constrains("l10n_cr_fe_sucursal_id", "l10n_cr_fe_caja_id")
    def _check_l10n_cr_fe_caja_de_sucursal(self):
        for move in self:
            if (
                move.l10n_cr_fe_caja_id
                and move.l10n_cr_fe_sucursal_id
                and move.l10n_cr_fe_caja_id.sucursal_id != move.l10n_cr_fe_sucursal_id
            ):
                raise ValidationError(
                    _("La caja FE debe pertenecer a la sucursal FE del comprobante.")
                )

    @api.onchange("l10n_cr_fe_sucursal_id")
    def _onchange_l10n_cr_fe_sucursal_id(self):
        if (
            self.l10n_cr_fe_caja_id
            and self.l10n_cr_fe_sucursal_id
            and self.l10n_cr_fe_caja_id.sucursal_id != self.l10n_cr_fe_sucursal_id
        ):
            self.l10n_cr_fe_caja_id = False

    @api.onchange("company_id")
    def _onchange_company_id_l10n_cr_fe_sucursal_caja(self):
        if self.company_id:
            self.l10n_cr_fe_sucursal_id = self.company_id.l10n_cr_fe_sucursal_id
            self.l10n_cr_fe_caja_id = self.company_id.l10n_cr_fe_caja_id

    def _l10n_cr_fe_factura_cobrada_para_emision(self):
        """Factura de venta cobrada al 100% (Odoo 19 puede usar in_payment con saldo 0)."""
        self.ensure_one()
        if self.move_type != "out_invoice" or self.state != "posted":
            return False
        currency = self.currency_id or self.company_id.currency_id
        if not currency or not currency.is_zero(self.amount_residual):
            return False
        return self.payment_state in ("paid", "in_payment")

    def _l10n_cr_fe_cumple_condicion_pago_emision(self):
        """Facturas: cobradas al 100%. NC: registradas y vinculadas (no requieren «Pagar»)."""
        self.ensure_one()
        if self.env.context.get("ae360_fe_tras_cobro_declarado"):
            return self.state == "posted" and self.move_type in (
                "out_invoice",
                "out_refund",
            )
        if self.state != "posted":
            return False
        if self.move_type == "out_refund":
            return bool(self.reversed_entry_id)
        if self.move_type == "out_invoice":
            return self._l10n_cr_fe_factura_cobrada_para_emision()
        return False

    @api.model
    def _l10n_cr_fe_dominio_factura_cobrada_para_emision(self):
        """Dominio ORM: facturas cobradas (paid o in_payment sin saldo)."""
        return [
            ("move_type", "=", "out_invoice"),
            "|",
            ("payment_state", "=", "paid"),
            "&",
            ("payment_state", "=", "in_payment"),
            ("amount_residual", "=", 0),
        ]

    @api.model
    def _l10n_cr_fe_dominio_listos_para_emision(self):
        """Facturas cobradas o NC registradas con factura de referencia."""
        return [
            ("state", "=", "posted"),
            ("l10n_cr_fe_estado", "in", ["na", "pendiente"]),
            ("company_id.l10n_cr_fe_habilitado", "=", True),
            "|",
            "&",
            ("move_type", "=", "out_refund"),
            ("reversed_entry_id", "!=", False),
            "&",
            ("move_type", "=", "out_invoice"),
            "|",
            ("payment_state", "=", "paid"),
            "&",
            ("payment_state", "=", "in_payment"),
            ("amount_residual", "=", 0),
        ]

    def _l10n_cr_fe_notas_credito_vinculadas(self):
        """NC de cliente vinculadas a esta factura (excepto canceladas)."""
        self.ensure_one()
        return self.reversal_move_ids.filtered(
            lambda m: m.move_type == "out_refund" and m.state != "cancel"
        )

    def _l10n_cr_fe_puede_crear_nota_credito_desde_factura(self):
        """Indica si la factura admite otra NC (para botones del panel FE)."""
        self.ensure_one()
        try:
            self._l10n_cr_fe_validar_nueva_nota_credito()
        except UserError:
            return False
        return True

    def _l10n_cr_fe_validar_nueva_nota_credito(self):
        """Evita NC duplicadas cuando la factura ya fue revertida o hay borrador pendiente."""
        self.ensure_one()
        if self.move_type != "out_invoice" or self.state != "posted":
            return
        borradores = self._l10n_cr_fe_notas_credito_vinculadas().filtered(
            lambda m: m.state == "draft"
        )
        if borradores:
            raise UserError(
                _(
                    "Ya existe una nota de crédito en borrador vinculada a %(factura)s: %(nc)s. "
                    "Confírmela, cancélela o elimine el documento completo antes de crear otra."
                )
                % {
                    "factura": self.display_name,
                    "nc": ", ".join(borradores.mapped("name")),
                }
            )
        if self.payment_state == "reversed":
            raise UserError(
                _(
                    "La factura %(factura)s ya fue revertida por completo. "
                    "No puede crear otra nota de crédito."
                )
                % {"factura": self.display_name}
            )
        publicadas = self._l10n_cr_fe_notas_credito_vinculadas().filtered(
            lambda m: m.state == "posted"
        )
        moneda = self.company_id.currency_id
        if publicadas and moneda.compare_amounts(self.amount_residual, 0) <= 0:
            raise UserError(
                _(
                    "Ya existen notas de crédito que cubren el saldo de %(factura)s: %(nc)s. "
                    "Solo puede crear otra NC si la factura aún tiene saldo pendiente "
                    "(corrección parcial ante Hacienda)."
                )
                % {
                    "factura": self.display_name,
                    "nc": ", ".join(publicadas.mapped("name")),
                }
            )

    def action_reverse(self):
        for factura in self.filtered(
            lambda m: m.move_type == "out_invoice" and m.is_sale_document(include_receipts=True)
        ):
            factura._l10n_cr_fe_validar_nueva_nota_credito()
        return super().action_reverse()

    def _l10n_cr_fe_puede_devolver_a_cola(self):
        self.ensure_one()
        return (
            self.move_type in ("out_invoice", "out_refund")
            and self._l10n_cr_fe_cumple_condicion_pago_emision()
            and self.l10n_cr_fe_estado in ("na", "pendiente")
            and self._l10n_cr_fe_sin_envio_hacienda()
        )

    def _l10n_cr_fe_puede_reintentar_envio_manual(self):
        self.ensure_one()
        if self.l10n_cr_fe_estado in _ESTADOS_FE_BLOQUEAN_REINTENTO:
            return False
        if self.l10n_cr_fe_estado in _ESTADOS_FE_BLOQUEAN_EMISION and not self._l10n_cr_fe_sin_envio_hacienda():
            return False
        try:
            self._l10n_cr_fe_validar_envio_hacienda()
        except UserError:
            return False
        return True

    def _l10n_cr_fe_programar_emision_tras_pago(self):
        """Marca pendiente y encola emisión automática tras pago (o publicación ya pagada)."""
        candidatas = self.filtered(lambda m: m._l10n_cr_fe_es_candidata_emision_automatica())
        if not candidatas:
            return
        por_marcar = candidatas.filtered(lambda m: m.l10n_cr_fe_estado == "na")
        if por_marcar:
            por_marcar.write({"l10n_cr_fe_estado": "pendiente"})
        self.env.cr.postcommit.add(
            partial(
                type(self)._l10n_cr_fe_emitir_automatica_postcommit,
                self.env.cr.dbname,
                tuple(candidatas.ids),
            )
        )

    def write(self, vals):
        if {"l10n_cr_fe_sucursal_id", "l10n_cr_fe_caja_id"} & set(vals):
            for move in self:
                if move._l10n_cr_fe_sin_envio_hacienda():
                    continue
                if self._l10n_cr_fe_m2o_vals_cambia(
                    vals, "l10n_cr_fe_sucursal_id", move.l10n_cr_fe_sucursal_id
                ) or self._l10n_cr_fe_m2o_vals_cambia(
                    vals, "l10n_cr_fe_caja_id", move.l10n_cr_fe_caja_id
                ):
                    raise UserError(
                        _(
                            "No se puede cambiar sucursal o caja FE: el comprobante "
                            "ya tiene XML de envío registrado en Hacienda."
                        )
                    )
        res = super().write(vals)
        borradores = self.filtered(
            lambda m: m.state == "draft"
            and m.move_type in ("out_invoice", "out_refund", "in_invoice", "in_refund")
        )
        if borradores:
            borradores._ae360_eliminar_lineas_factura_vacias()
        nuevo_estado = vals.get("l10n_cr_fe_estado")
        if nuevo_estado in ("aceptado", "aceptado_par", "rechazado"):
            pendientes = self.filtered(lambda m: not m.l10n_cr_fe_fecha_respuesta_hacienda)
            if pendientes:
                super(AccountMove, pendientes).write(
                    {"l10n_cr_fe_fecha_respuesta_hacienda": fields.Datetime.now()}
                )
        return res

    def _ae360_eliminar_lineas_factura_vacias(self):
        """Quita filas editables sin producto que quedan al confirmar (qty/precio en cero)."""
        for move in self:
            if move.move_type not in ("out_invoice", "out_refund", "in_invoice", "in_refund"):
                continue
            vacias = move.invoice_line_ids.filtered(
                lambda line: line.display_type in ("product", False)
                and not line.product_id
                and move.currency_id.is_zero(line.price_total)
            )
            if vacias:
                vacias.unlink()

    def action_post(self):
        borradores = self.filtered(lambda move: move.state == "draft")
        if borradores:
            borradores._ae360_eliminar_lineas_factura_vacias()
        return super().action_post()

    def _post(self, soft=True):
        publicados = super()._post(soft=soft)
        if self.env.context.get("l10n_cr_fe_sin_pdf_tras_publicar"):
            return publicados
        ventas = publicados.filtered(
            lambda m: m.state == "posted" and m.move_type in ("out_invoice", "out_refund")
        )
        ventas._l10n_cr_fe_generar_pdf_correo_tras_publicacion()
        ventas.filtered(
            lambda m: m._l10n_cr_fe_cumple_condicion_pago_emision()
        )._l10n_cr_fe_programar_emision_tras_pago()
        return publicados

    def _l10n_cr_fe_es_candidata_emision_automatica(self):
        self.ensure_one()
        if self.move_type not in ("out_invoice", "out_refund"):
            return False
        if not self.company_id.l10n_cr_fe_habilitado:
            return False
        if not self._l10n_cr_fe_cumple_condicion_pago_emision():
            return False
        if self.l10n_cr_fe_estado in _ESTADOS_FE_BLOQUEAN_EMISION:
            return False
        tipo = (self.l10n_cr_fe_tipo_comprobante or "").strip()
        if self.move_type == "out_refund":
            return tipo == "03"
        if self.move_type == "out_invoice":
            return tipo in ("01", "02", "04")
        return False

    def _invoice_paid_hook(self):
        super()._invoice_paid_hook()
        self._l10n_cr_fe_programar_emision_tras_pago()

    @api.model
    def _l10n_cr_fe_limite_lote_cron_emision(self):
        """Máximo de facturas por ejecución del cron (configuración por compañía FE)."""
        companies = self.env["res.company"].sudo().search([("l10n_cr_fe_habilitado", "=", True)])
        if not companies:
            return 10
        lotes = [max(1, min(int(c.l10n_cr_fe_cron_emision_lote or 10), 50)) for c in companies]
        return min(lotes)

    def _l10n_cr_fe_aplicar_resultado_correo(self, resultado):
        """Persiste estado y log del envío de correo FE."""
        self.ensure_one()
        estado = resultado.get("estado") or "error"
        mensaje = (resultado.get("mensaje") or "")[:500]
        valores = {
            "l10n_cr_fe_correo_estado": estado,
            "l10n_cr_fe_correo_mensaje": mensaje,
        }
        if estado == "enviado":
            valores["l10n_cr_fe_correo_fecha"] = fields.Datetime.now()
        self.write(valores)
        origen = (self.env.context.get("l10n_cr_fe_log_origen") or _("Correo FE")).strip()
        lineas_log = [
            _("Estado: %s") % estado,
            _("Mensaje: %s") % (mensaje or "—"),
        ]
        if resultado.get("destinatario"):
            lineas_log.append(_("Destinatario: %s") % resultado.get("destinatario"))
        self._l10n_cr_fe_log_correo_evento(lineas_log, origen=origen)

    def _l10n_cr_fe_marcar_correo_pendiente_tras_emision(self):
        """Encola correo al cliente tras emisión exitosa a Hacienda."""
        self.ensure_one()
        compania = self.company_id
        if not compania.l10n_cr_fe_correo_auto_tras_emision:
            self.write(
                {
                    "l10n_cr_fe_correo_estado": "omitido",
                    "l10n_cr_fe_correo_mensaje": _("Correo automático desactivado en configuración FE."),
                }
            )
            self._l10n_cr_fe_log_correo_evento(
                [_("Correo automático desactivado en configuración FE.")],
                origen=_("Tras emisión"),
            )
            return
        if self.l10n_cr_fe_estado == "rechazado":
            self.write(
                {
                    "l10n_cr_fe_correo_estado": "omitido",
                    "l10n_cr_fe_correo_mensaje": _("Comprobante rechazado por Hacienda."),
                }
            )
            self._l10n_cr_fe_log_correo_evento(
                [_("Comprobante rechazado por Hacienda; no se encola correo.")],
                origen=_("Tras emisión"),
            )
            return
        if not (self.l10n_cr_fe_xml_respuesta or "").strip():
            self.write(
                {
                    "l10n_cr_fe_correo_estado": "pendiente",
                    "l10n_cr_fe_correo_mensaje": _(
                        "Pendiente: falta respuesta de Hacienda para enviar el correo al cliente."
                    ),
                }
            )
            self._l10n_cr_fe_log_correo_evento(
                [_("No se encola correo: el comprobante aún no tiene respuesta de Hacienda.")],
                origen=_("Tras emisión"),
            )
            return
        if self.l10n_cr_fe_estado != "aceptado":
            self.write(
                {
                    "l10n_cr_fe_correo_estado": "pendiente",
                    "l10n_cr_fe_correo_mensaje": _(
                        "Pendiente: el comprobante no tiene estado final aceptado para correo."
                    ),
                }
            )
            self._l10n_cr_fe_log_correo_evento(
                [
                    _(
                        "No se encola correo: estado FE actual «%s» sin aceptación final."
                    )
                    % (self.l10n_cr_fe_estado or "na")
                ],
                origen=_("Tras emisión"),
            )
            return
        if not (self.partner_id.commercial_partner_id.email or "").strip():
            self.write(
                {
                    "l10n_cr_fe_correo_estado": "sin_correo",
                    "l10n_cr_fe_correo_mensaje": _("El cliente no tiene correo electrónico."),
                }
            )
            self._l10n_cr_fe_log_correo_evento(
                [_("El cliente no tiene correo electrónico.")],
                origen=_("Tras emisión"),
            )
            return
        if not self.l10n_cr_fe_pdf_factura_electronica and not self._l10n_cr_fe_generar_y_guardar_pdf_tras_emision():
            self.write(
                {
                    "l10n_cr_fe_correo_estado": "pendiente",
                    "l10n_cr_fe_correo_mensaje": _("Pendiente: falta PDF de representación."),
                }
            )
            return
        self.write(
            {
                "l10n_cr_fe_correo_estado": "pendiente",
                "l10n_cr_fe_correo_mensaje": _("En cola para envío de correo al cliente."),
            }
        )
        self._l10n_cr_fe_log_correo_evento(
            [_("Encolado para envío automático al cliente.")],
            origen=_("Tras emisión"),
        )

    def _l10n_cr_fe_enviar_correo_comprobante(self):
        """Envía correo con PDF/XML respetando el intervalo anti-bloqueo."""
        from odoo.addons.ae360_fe.cr_fe_services.emission.fe_correo_comprobante import enviar_correo_comprobante_fe

        self.ensure_one()
        resultado = enviar_correo_comprobante_fe(self)
        self._l10n_cr_fe_aplicar_resultado_correo(resultado)
        return resultado

    @api.model
    def cron_l10n_cr_fe_enviar_correos_pendientes(self):
        """Procesa la cola de correos FE (un envío por compañía y pasada)."""
        companies = self.env["res.company"].sudo().search(
            [("l10n_cr_fe_habilitado", "=", True), ("l10n_cr_fe_correo_auto_tras_emision", "=", True)]
        )
        for compania in companies:
            pendientes = self.search(
                [
                    ("company_id", "=", compania.id),
                    ("move_type", "in", ("out_invoice", "out_refund")),
                    ("l10n_cr_fe_correo_estado", "in", ("pendiente", "espera", "error")),
                    ("l10n_cr_fe_estado", "=", "aceptado"),
                    ("l10n_cr_fe_xml_respuesta", "!=", False),
                    ("l10n_cr_fe_xml_respuesta", "!=", ""),
                ],
                limit=3,
                order="l10n_cr_fe_fecha_envio asc, id asc",
            )
            for factura in pendientes:
                try:
                    factura._l10n_cr_fe_enviar_correo_comprobante()
                except Exception:  # noqa: BLE001
                    _logger.exception(
                        "ae360_fe: cron correo FE falló (move id=%s)", factura.id
                    )
                if factura.l10n_cr_fe_correo_estado == "enviado":
                    break

    @api.model
    def cron_l10n_cr_fe_emitir_ventas_pagadas_pendientes(self):
        """Recupera facturas pagadas que quedaron en na/pendiente si el hook de pago no corrió."""
        self._l10n_cr_fe_normalizar_errores_previos_a_pendiente()
        recuperados = self._l10n_cr_fe_recuperar_en_cola_estancados()
        if recuperados:
            _logger.info(
                "ae360_fe: %s documento(s) recuperados de en_cola → pendiente.", recuperados
            )
        limite = self._l10n_cr_fe_limite_lote_cron_emision()
        facturas = self.search(
            self._l10n_cr_fe_dominio_ventas_pagadas_sin_envio(), limit=limite, order="id asc"
        )
        from odoo.addons.ae360_fe.cr_fe_services.emission.factura_electronica_venta_emitir import (
            emitir_factura_electronica_venta_pagada,
        )

        for factura in facturas:
            if not factura._l10n_cr_fe_es_candidata_emision_automatica():
                continue
            try:
                with self.env.cr.savepoint():
                    emitir_factura_electronica_venta_pagada(
                        factura.with_context(
                            **self._l10n_cr_fe_contexto_emision_lote(_("Cron FE"))
                        )
                    )
            except Exception:  # noqa: BLE001
                _logger.exception(
                    "ae360_fe: cron emisión FE falló (movimiento id=%s, %s).",
                    factura.id,
                    factura.name,
                )
        self.action_fe_polling(limit=limite)
        self.cron_l10n_cr_fe_enviar_correos_pendientes()

    @staticmethod
    def _l10n_cr_fe_emitir_automatica_postcommit(nombre_bd, ids_facturas):
        """Tras confirmar el pago: emisión FE en otro cursor (no bloquea la transacción del pago)."""
        from odoo import api
        from odoo.modules.registry import Registry
        from odoo.orm.utils import SUPERUSER_ID

        from odoo.addons.ae360_fe.cr_fe_services.emission.factura_electronica_venta_emitir import (
            emitir_factura_electronica_venta_pagada,
        )

        registro = Registry.new(nombre_bd)
        with registro.cursor() as cursor_nuevo:
            entorno = api.Environment(cursor_nuevo, SUPERUSER_ID, {})
            facturas = entorno["account.move"].browse(ids_facturas).exists()
            for factura in facturas:
                if not factura._l10n_cr_fe_es_candidata_emision_automatica():
                    continue
                try:
                    with entorno.cr.savepoint():
                        emitir_factura_electronica_venta_pagada(
                            factura.with_context(
                                **entorno["account.move"]._l10n_cr_fe_contexto_emision_lote(
                                    _("Emisión automática tras pago")
                                )
                            )
                        )
                except Exception:  # noqa: BLE001
                    _logger.exception(
                        "ae360_fe: fallo emisión automática FE tras pago (movimiento id=%s).",
                        factura.id,
                    )
                cursor_nuevo.commit()

    def _l10n_cr_fe_generar_pdf_correo_tras_publicacion(self):
        """Al publicar la factura de venta, genera el mismo PDF que usará el correo (informe por defecto)."""
        for movimiento in self:
            try:
                bytes_pdf = movimiento._l10n_cr_fe_generar_bytes_pdf_representacion()
            except Exception as exc:  # noqa: BLE001
                _logger.warning(
                    "ae360_fe: PDF de correo no generado al publicar la factura %s: %s",
                    movimiento.name or movimiento.id,
                    exc,
                )
                continue
            try:
                movimiento.l10n_cr_fe_guardar_pdf_representacion(bytes_pdf)
            except Exception as exc:  # noqa: BLE001
                _logger.warning(
                    "ae360_fe: no se pudo guardar el PDF FE al publicar %s: %s",
                    movimiento.name or movimiento.id,
                    exc,
                )

    def _l10n_cr_fe_idioma_pdf_representacion(self):
        """Idioma del PDF FE: español CR si la compañía no está en es_*."""
        self.ensure_one()
        lang = (self.company_id.partner_id.lang or "es_CR").strip()
        if not lang.lower().startswith("es"):
            return "es_CR"
        return lang

    def _l10n_cr_fe_generar_qr_src_pdf(self, valor):
        """QR embebido para PDF (data URI); fallbacks si reportlab falla."""
        import base64
        from urllib.parse import quote_plus

        qr_valor = (valor or "").strip()
        if not qr_valor:
            return ""
        png_bytes = None
        try:
            png_bytes = self.env["ir.actions.report"].sudo().barcode(
                "QR",
                qr_valor,
                width=256,
                height=256,
                barLevel="M",
            )
        except Exception as exc:  # noqa: BLE001
            _logger.debug("ae360_fe: barcode QR reportlab (%s): %s", qr_valor[:20], exc)
        if not png_bytes:
            try:
                import io

                import qrcode

                imagen = qrcode.make(qr_valor)
                buffer = io.BytesIO()
                imagen.save(buffer, format="PNG")
                png_bytes = buffer.getvalue()
            except Exception as exc:  # noqa: BLE001
                _logger.warning("ae360_fe: fallback qrcode lib falló: %s", exc)
        if png_bytes:
            return "data:image/png;base64,%s" % base64.b64encode(png_bytes).decode("ascii")
        base_url = (self.env["ir.config_parameter"].sudo().get_param("web.base.url") or "").rstrip("/")
        if base_url:
            return (
                "%s/report/barcode/?barcode_type=QR&value=%s&width=256&height=256&barLevel=M"
                % (base_url, quote_plus(qr_valor))
            )
        return ""


    def _l10n_cr_fe_texto_legal_pdf_html(self):
        """Pie legal del PDF FE (mismo texto que Impresión AE360: ae360_ticket_texto_legal)."""
        from markupsafe import Markup, escape as html_escape

        self.ensure_one()
        compania = self.company_id.sudo()
        if "ae360_ticket_texto_legal" in compania._fields:
            fuente = (compania.ae360_ticket_texto_legal or "").strip()
        else:
            fuente = ""
        if not fuente:
            fuente = (
                "Comprobante emitido conforme Resolución DGT-RES-027-2024 Versión 4.4. "
                "Consulte la validez del comprobante en el portal de ATV / Hacienda."
            )
        lineas_html = []
        for linea in fuente.replace("\r\n", "\n").split("\n"):
            trozos = []
            resto = linea
            while "**" in resto:
                antes, _, resto = resto.partition("**")
                if antes:
                    trozos.append(html_escape(antes))
                if "**" in resto:
                    negrita, _, resto = resto.partition("**")
                    trozos.append(
                        Markup('<strong>%s</strong>') % html_escape(negrita)
                    )
            if resto:
                trozos.append(html_escape(resto))
            lineas_html.append(Markup("").join(trozos) if trozos else Markup("&nbsp;"))
        return Markup("<br/>").join(lineas_html)

    def _l10n_cr_fe_titulo_documento_pdf(self):
        """Título del comprobante en la representación gráfica según tipo Hacienda."""
        self.ensure_one()
        mapa = {
            "01": "FACTURA ELECTRÓNICA",
            "02": "NOTA DE DÉBITO ELECTRÓNICA",
            "03": "NOTA DE CRÉDITO ELECTRÓNICA",
            "04": "TIQUETE ELECTRÓNICO",
        }
        tipo = (self.l10n_cr_fe_tipo_comprobante or "").strip()
        return mapa.get(tipo, "COMPROBANTE ELECTRÓNICO")

    def _l10n_cr_fe_datos_cabecera_pdf(self):
        """Datos de empresa y contacto para la cabecera del PDF FE."""
        from odoo.tools.image import image_data_uri

        self.ensure_one()
        company = self.company_id
        partner = company.partner_id.sudo()
        contacto = []
        if partner.street:
            contacto.append(partner.street)
        if partner.city:
            contacto.append(partner.city)
        telefonos = " / ".join(
            t
            for fname in ("phone", "mobile")
            if fname in partner._fields
            for t in [partner[fname]]
            if (t or "").strip()
        )
        if telefonos:
            contacto.append("Tel: %s" % telefonos)
        if partner.email:
            contacto.append(partner.email)
        if partner.website:
            contacto.append(
                partner.website.replace("https://", "").replace("http://", "")
            )
        logo_src = image_data_uri(company.logo) if company.logo else ""
        return {
            "nombre": company.name or partner.name or "",
            "pais": partner.country_id.name or "",
            "tax_id": partner.vat or "",
            "logo_src": logo_src,
            "iniciales": (company.name or partner.name or "LP")[:2].upper(),
            "lineas_contacto": contacto,
        }

    def _ae360_nombre_cliente_comprobante(self):
        """Nombre receptor mostrado en PDF (sin tocar la ficha del contacto)."""
        self.ensure_one()
        nombre_manual = ""
        if "ae360_partner_display_name" in self._fields:
            nombre_manual = (self.ae360_partner_display_name or "").strip()
        return nombre_manual or (self.partner_id.name or "").strip()

    def _l10n_cr_fe_format_monto_pdf(self, monto):
        """Formatea importes para PDF sin glifos no soportados por wkhtmltopdf (p. ej. ₡)."""
        from odoo.tools.misc import formatLang

        self.ensure_one()
        moneda = self.currency_id
        numero = formatLang(
            self.env,
            monto,
            grouping=True,
            digits=moneda.decimal_places,
            currency_obj=None,
        )
        if moneda.name == "CRC":
            return "\u00a2 %s" % numero
        simbolo = (moneda.symbol or moneda.name or "").strip()
        return "%s %s" % (simbolo, numero) if simbolo else numero

    def _l10n_cr_fe_datos_representacion_pdf(self):
        """Datos para QWeb: clave, QR embebido y número de documento FE."""
        self.ensure_one()
        clave = (self.l10n_cr_fe_clave or "").strip()
        consecutivo = (self.l10n_cr_fe_consecutivo or "").strip()
        qr_valor = clave if len(clave) == 50 else (consecutivo if len(consecutivo) == 20 else "")
        qr_src = self._l10n_cr_fe_generar_qr_src_pdf(qr_valor)
        return {
            "clave": clave,
            "consecutivo": consecutivo,
            "qr_valor": qr_valor,
            "qr_src": qr_src,
            "numero_documento_fe": consecutivo or self.name,
            "titulo_documento": self._l10n_cr_fe_titulo_documento_pdf(),
            "texto_legal_html": self._l10n_cr_fe_texto_legal_pdf_html(),
        }

    @api.model
    def l10n_cr_fe_formatear_xml(self, texto_xml):
        """Indenta XML para lectura en el panel FE."""
        texto = (texto_xml or "").strip()
        if not texto:
            return ""
        if "<" not in texto or ">" not in texto:
            return texto
        try:
            from lxml import etree

            raiz = etree.fromstring(texto.encode("utf-8", errors="replace"))
            return etree.tostring(
                raiz,
                pretty_print=True,
                encoding="unicode",
                xml_declaration=False,
            )
        except Exception:  # noqa: BLE001
            return texto

    @api.model
    def _l10n_cr_fe_enriquecer_valor_respuesta(self, campo, valor):
        """Traduce códigos 1/2/3 e ind-estado para el grid del panel."""
        from odoo.addons.ae360_fe.cr_fe_services.hacienda.hacienda_client import (
            etiqueta_codigo_mensaje_hacienda,
            etiqueta_ind_estado_hacienda,
            normalizar_ind_estado_hacienda,
        )

        campo_txt = str(campo or "")
        campo_norm = campo_txt.lower().replace(" ", "").replace("/", "").replace("-", "").replace("_", "")
        valor_txt = str(valor if valor is not None else "").strip()
        if not valor_txt:
            return valor_txt
        if campo_norm in ("inestado", "indestado", "estado") or campo_norm.endswith("inestado"):
            if valor_txt.isdigit() or normalizar_ind_estado_hacienda(valor_txt):
                return f"{valor_txt} — {etiqueta_ind_estado_hacienda(valor_txt)}"
        if campo_norm.endswith("mensaje") and "detalle" not in campo_norm:
            if valor_txt in ("1", "2", "3"):
                return etiqueta_codigo_mensaje_hacienda(valor_txt)
        if campo_norm.endswith("estadomensaje"):
            if valor_txt in ("1", "2", "3"):
                return etiqueta_codigo_mensaje_hacienda(valor_txt)
            return f"{valor_txt} — {etiqueta_ind_estado_hacienda(valor_txt)}"
        if campo_txt.endswith("Mensaje") and valor_txt in ("1", "2", "3"):
            return etiqueta_codigo_mensaje_hacienda(valor_txt)
        if campo_txt.endswith("EstadoMensaje"):
            if valor_txt in ("1", "2", "3"):
                return etiqueta_codigo_mensaje_hacienda(valor_txt)
            return f"{valor_txt} — {etiqueta_ind_estado_hacienda(valor_txt)}"
        return valor_txt

    @api.model
    def _l10n_cr_fe_aplanar_json_respuesta(self, datos, prefijo=""):
        """Convierte JSON de respuesta Hacienda en filas {campo, valor}."""
        from odoo.addons.ae360_fe.cr_fe_services.hacienda.hacienda_client import (
            etiqueta_ind_estado_hacienda,
        )

        filas = []
        if isinstance(datos, dict):
            for clave_json, valor in datos.items():
                nombre = f"{prefijo}.{clave_json}" if prefijo else str(clave_json)
                if clave_json in ("ind-estado", "indEstado", "ind_estado"):
                    valor_txt = str(valor if valor is not None else "")
                    filas.append(
                        {
                            "campo": _("Estado Hacienda (API)"),
                            "valor": f"{valor_txt} — {etiqueta_ind_estado_hacienda(valor_txt)}",
                        }
                    )
                    continue
                if clave_json in ("respuesta-xml", "respuestaXml", "respuesta_xml", "comprobanteXml"):
                    continue
                if clave_json == "indEstadoLegible":
                    filas.append({"campo": _("Estado Hacienda"), "valor": str(valor or "")})
                    continue
                if isinstance(valor, (dict, list)):
                    filas.extend(self._l10n_cr_fe_aplanar_json_respuesta(valor, nombre))
                else:
                    valor_txt = str(valor if valor is not None else "")
                    filas.append(
                        {
                            "campo": nombre,
                            "valor": self._l10n_cr_fe_enriquecer_valor_respuesta(nombre, valor_txt),
                        }
                    )
        elif isinstance(datos, list):
            for indice, item in enumerate(datos):
                filas.extend(
                    self._l10n_cr_fe_aplanar_json_respuesta(item, f"{prefijo}[{indice}]")
                )
        return filas

    @api.model
    def _l10n_cr_fe_aplanar_xml_respuesta(self, elemento, prefijo=""):
        """Aplana un nodo XML en filas {campo, valor} legibles."""
        from lxml import etree

        filas = []
        nombre = etree.QName(elemento).localname
        ruta = f"{prefijo} / {nombre}" if prefijo else nombre
        hijos = list(elemento)
        texto = (elemento.text or "").strip()
        if hijos:
            for hijo in hijos:
                filas.extend(self._l10n_cr_fe_aplanar_xml_respuesta(hijo, ruta))
        elif texto:
            filas.append(
                {
                    "campo": ruta,
                    "valor": self._l10n_cr_fe_enriquecer_valor_respuesta(ruta, texto[:4000]),
                }
            )
        elif elemento.attrib:
            attrs = ", ".join(f'{k}="{v}"' for k, v in elemento.attrib.items())
            filas.append({"campo": ruta, "valor": attrs[:4000]})
        return filas

    @api.model
    def _l10n_cr_fe_filas_desde_bloque_respuesta(self, bloque):
        """Parsea un bloque (JSON, XML o texto) de la respuesta almacenada."""
        parte = (bloque or "").strip()
        if not parte:
            return []
        if parte.startswith("{"):
            try:
                datos = json.loads(parte)
            except (TypeError, ValueError):
                return [{"campo": _("JSON"), "valor": parte[:8000]}]
            return self._l10n_cr_fe_aplanar_json_respuesta(datos)
        if parte.startswith("<") and ">" in parte:
            try:
                from lxml import etree

                raiz = etree.fromstring(parte.encode("utf-8", errors="replace"))
                return self._l10n_cr_fe_aplanar_xml_respuesta(raiz)
            except Exception:  # noqa: BLE001
                return [{"campo": _("XML"), "valor": parte[:8000]}]
        return [{"campo": _("Detalle"), "valor": parte[:8000]}]

    @api.model
    def _l10n_cr_fe_seleccionar_texto_vista_respuesta(self, bloques):
        """Elige el bloque más útil para mostrar arriba (prioriza XML)."""
        xml_bloques = []
        json_bloques = []
        otros = []
        for bloque in bloques:
            parte = (bloque or "").strip()
            if not parte:
                continue
            if parte.startswith("<") and ">" in parte:
                xml_bloques.append(parte)
            elif parte.startswith("{"):
                json_bloques.append(parte)
            else:
                otros.append(parte)
        if xml_bloques:
            return xml_bloques[-1]
        if json_bloques:
            try:
                return json.dumps(
                    json.loads(json_bloques[-1]),
                    ensure_ascii=False,
                    indent=2,
                )
            except (TypeError, ValueError):
                return json_bloques[-1]
        if otros:
            return otros[-1]
        return ""

    @api.model
    def _l10n_cr_fe_extraer_xml_desde_bloques_respuesta(self, bloques):
        """Devuelve el bloque XML de MensajeHacienda (prioriza el último XML válido)."""
        xml_encontrado = ""
        for bloque in bloques:
            parte = (bloque or "").strip()
            if not parte.startswith("<") or ">" not in parte:
                continue
            try:
                from lxml import etree

                etree.fromstring(parte.encode("utf-8", errors="replace"))
                xml_encontrado = parte
            except Exception:  # noqa: BLE001
                continue
        return xml_encontrado

    @api.model
    def _l10n_cr_fe_formatear_texto_vista_respuesta(self, texto_vista, es_xml=False):
        texto = (texto_vista or "").strip()
        if not texto:
            return ""
        if es_xml or (texto.startswith("<") and ">" in texto):
            return self.l10n_cr_fe_formatear_xml(texto) or texto
        if texto.startswith("{"):
            try:
                return json.dumps(json.loads(texto), ensure_ascii=False, indent=2)
            except (TypeError, ValueError):
                return texto
        return texto

    @api.model
    def _l10n_cr_fe_normalizar_texto_hacienda(self, texto):
        """Limpia entidades HTML y saltos de línea de mensajes Hacienda."""
        import html

        limpio = html.unescape(str(texto or ""))
        limpio = limpio.replace("\r\n", "\n").replace("\r", "\n")
        limpio = limpio.replace("&#13;", "\n").replace("&#10;", "\n")
        return limpio.strip()

    @api.model
    def _l10n_cr_fe_texto_elemento_xml_local(self, raiz, nombre_local):
        from lxml import etree

        nodos = raiz.xpath(f"//*[local-name()='{nombre_local}']")
        if not nodos:
            return ""
        return self._l10n_cr_fe_normalizar_texto_hacienda("".join(nodos[0].itertext()))

    @api.model
    def _l10n_cr_fe_indice_cierre_corchete(self, texto, inicio):
        """Cierra el corchete `[` en ``inicio`` respetando corchetes anidados."""
        profundidad = 0
        for indice in range(inicio, len(texto)):
            caracter = texto[indice]
            if caracter == "[":
                profundidad += 1
            elif caracter == "]":
                profundidad -= 1
                if profundidad == 0:
                    return indice
        return -1

    @api.model
    def _l10n_cr_fe_detalle_mensaje_sin_contenido(self, texto):
        """True cuando Hacienda no envía detalle real (p. ej. aceptado → «.»)."""
        limpio = self._l10n_cr_fe_normalizar_texto_hacienda(texto)
        if not limpio:
            return True
        if limpio in (".", "-", "—", "–", "N/A", "n/a", "NA", "na"):
            return True
        return False

    @api.model
    def _l10n_cr_fe_es_encabezado_errores_hacienda(self, linea):
        norm = (linea or "").lower().replace(" ", "")
        return norm.startswith("codigo,mensaje,fila,columna")

    @api.model
    def _l10n_cr_fe_formatear_linea_error_hacienda(self, linea):
        """Limpia filas CSV de Hacienda: código, mensaje legible; sin comillas ni «, 0, 0»."""
        linea = (linea or "").strip()
        if not linea or self._l10n_cr_fe_es_encabezado_errores_hacienda(linea):
            return ""
        sin_posicion = re.sub(r",\s*0\s*,\s*0\s*$", "", linea)
        coincidencia = re.match(r'^(-?\d+)\s*,\s*""(.*)""\s*$', sin_posicion, re.DOTALL)
        if coincidencia:
            return f"{coincidencia.group(1)}: {coincidencia.group(2).strip()}"
        coincidencia = re.match(r'^(-?\d+)\s*,\s*"(.*)"\s*$', sin_posicion, re.DOTALL)
        if coincidencia:
            return f"{coincidencia.group(1)}: {coincidencia.group(2).strip()}"
        coincidencia = re.match(r"^(-?\d+)\s*,\s*(.+)$", sin_posicion, re.DOTALL)
        if coincidencia and coincidencia.group(1).lstrip("-").isdigit():
            mensaje = coincidencia.group(2).strip().strip('"')
            if mensaje:
                return f"{coincidencia.group(1)}: {mensaje}"
        return sin_posicion.strip('"')

    @api.model
    def _l10n_cr_fe_lineas_crudas_errores_detalle_mensaje(self, texto):
        """Extrae líneas de error del bloque DetalleMensaje (sin texto introductorio)."""
        texto = self._l10n_cr_fe_normalizar_texto_hacienda(texto)
        if not texto:
            return []
        if "[" in texto:
            ini = texto.index("[")
            fin = self._l10n_cr_fe_indice_cierre_corchete(texto, ini)
            if fin >= 0:
                bloque = texto[ini : fin + 1]
                interior = bloque.strip()[1:-1].strip()
                try:
                    parsed = json.loads(bloque)
                    if isinstance(parsed, list):
                        return [str(item).strip() for item in parsed if str(item).strip()]
                    if isinstance(parsed, str) and parsed.strip():
                        return [parsed.strip()]
                except (TypeError, ValueError):
                    pass
                return [
                    linea.strip()
                    for linea in interior.split("\n")
                    if linea.strip() and linea.strip() not in ("[", "]")
                ]
        return [linea.strip() for linea in texto.split("\n") if linea.strip()]

    @api.model
    def _l10n_cr_fe_desglosar_detalle_mensaje_hacienda(self, texto):
        """Filas Error N con mensajes legibles (sin observaciones ni encabezados CSV)."""
        if self._l10n_cr_fe_detalle_mensaje_sin_contenido(texto):
            return []
        filas = []
        indice = 0
        for linea in self._l10n_cr_fe_lineas_crudas_errores_detalle_mensaje(texto):
            if self._l10n_cr_fe_es_encabezado_errores_hacienda(linea):
                continue
            valor = self._l10n_cr_fe_formatear_linea_error_hacienda(linea)
            if not valor:
                continue
            indice += 1
            filas.append({"campo": _("Error %s") % indice, "valor": valor})
        return filas

    @api.model
    def _l10n_cr_fe_valor_primer_error_desde_filas(self, filas):
        """Primer mensaje de error para resúmenes cortos."""
        prefijo_error = _("Error")
        for fila in filas or []:
            campo = str(fila.get("campo") or "")
            valor = (fila.get("valor") or "").strip()
            if valor and campo.startswith(prefijo_error):
                return valor[:500]
        return ""

    @api.model
    def _l10n_cr_fe_filas_interpretacion_mensaje_hacienda_xml(self, xml_texto):
        """Filas legibles desde MensajeHacienda / MensajeReceptor (no árbol plano)."""
        from lxml import etree

        parte = (xml_texto or "").strip()
        if not parte.startswith("<"):
            return []
        try:
            raiz = etree.fromstring(parte.encode("utf-8", errors="replace"))
        except Exception:  # noqa: BLE001
            return []
        filas = []
        valor_mensaje = self._l10n_cr_fe_texto_elemento_xml_local(raiz, "Mensaje")
        if valor_mensaje:
            filas.append(
                {
                    "campo": _("Código mensaje"),
                    "valor": self._l10n_cr_fe_enriquecer_valor_respuesta("Mensaje", valor_mensaje),
                }
            )
        valor_detalle = self._l10n_cr_fe_texto_elemento_xml_local(raiz, "DetalleMensaje")
        if valor_detalle and not self._l10n_cr_fe_detalle_mensaje_sin_contenido(valor_detalle):
            filas.extend(self._l10n_cr_fe_desglosar_detalle_mensaje_hacienda(valor_detalle))
        return filas

    def _l10n_cr_fe_etiqueta_estado_tabla(self):
        """Etiqueta corta para listados (sin JSON ni XML)."""
        return dict(_ESTADOS_FE).get(self.l10n_cr_fe_estado or "", self.l10n_cr_fe_estado or "")

    def _l10n_cr_fe_resumen_mensaje_hacienda_corto(self, respuesta_hacienda=None):
        """Texto breve para columna de listados y campo mensaje_hacienda."""
        from odoo.addons.ae360_fe.cr_fe_services.hacienda.hacienda_client import (
            etiqueta_ind_estado_hacienda,
            mapear_ind_estado_hacienda_a_fe,
        )

        if respuesta_hacienda is not None:
            ind = getattr(respuesta_hacienda, "ind_estado", "") or ""
            if ind and ind not in ("no_encontrado", "timeout", "sin_conexion", "error_hacienda"):
                estado_fe = mapear_ind_estado_hacienda_a_fe(ind)
                if estado_fe:
                    return dict(_ESTADOS_FE).get(estado_fe, etiqueta_ind_estado_hacienda(ind))
                return etiqueta_ind_estado_hacienda(ind)
        texto = (self.l10n_cr_fe_xml_respuesta or "").strip()
        if texto:
            bloques = [b.strip() for b in texto.split("\n\n---\n\n") if b.strip()] or [texto]
            xml_raw = self._l10n_cr_fe_extraer_xml_desde_bloques_respuesta(bloques)
            if xml_raw:
                filas = self._l10n_cr_fe_filas_interpretacion_mensaje_hacienda_xml(xml_raw)
                primer_error = self._l10n_cr_fe_valor_primer_error_desde_filas(filas)
                if primer_error:
                    return primer_error[:500]
                for fila in filas:
                    if fila.get("campo") == _("Código mensaje"):
                        return (fila.get("valor") or "").strip()[:500]
        mensaje = (self.l10n_cr_fe_mensaje_hacienda or "").strip()
        if mensaje and not mensaje.startswith("{") and len(mensaje) < 400:
            return mensaje.split("\n")[0][:500]
        return self._l10n_cr_fe_etiqueta_estado_tabla()

    def l10n_cr_fe_datos_respuesta_hacienda_panel(self):
        """Texto de respuesta + filas parseadas para el modal del dashboard FE."""
        self.ensure_one()
        texto_completo = (self.l10n_cr_fe_xml_respuesta or "").strip()
        filas = []
        texto_vista = ""
        es_xml = False
        if texto_completo:
            bloques = [b.strip() for b in texto_completo.split("\n\n---\n\n") if b.strip()]
            if not bloques:
                bloques = [texto_completo]
            xml_raw = self._l10n_cr_fe_extraer_xml_desde_bloques_respuesta(bloques)
            if xml_raw:
                texto_vista = xml_raw
                es_xml = True
                filas = self._l10n_cr_fe_filas_interpretacion_mensaje_hacienda_xml(xml_raw)
            else:
                texto_vista = self._l10n_cr_fe_seleccionar_texto_vista_respuesta(bloques) or texto_completo
                es_xml = texto_vista.strip().startswith("<") and ">" in texto_vista
                for bloque in bloques:
                    if bloque.startswith("{"):
                        try:
                            datos = json.loads(bloque)
                        except (TypeError, ValueError):
                            continue
                        from odoo.addons.ae360_fe.cr_fe_services.hacienda.hacienda_client import (
                            etiqueta_ind_estado_hacienda,
                        )

                        ind = str(
                            datos.get("ind-estado") or datos.get("indEstado") or ""
                        ).strip()
                        if ind:
                            filas.append(
                                {
                                    "campo": _("Estado Hacienda (API)"),
                                    "valor": etiqueta_ind_estado_hacienda(ind),
                                }
                            )
        if not filas:
            resumen = self._l10n_cr_fe_resumen_mensaje_hacienda_corto()
            if resumen:
                filas.append({"campo": _("Resumen"), "valor": resumen})
        if not texto_vista:
            texto_vista = texto_completo
        texto_formateado = self._l10n_cr_fe_formatear_texto_vista_respuesta(texto_vista, es_xml=es_xml)
        return {
            "texto_respuesta": texto_vista,
            "texto_respuesta_formateado": texto_formateado or texto_vista,
            "texto_respuesta_completo": texto_completo,
            "es_xml": es_xml,
            "filas": filas,
            "etiqueta_estado": self._l10n_cr_fe_etiqueta_estado_tabla(),
        }

    def _l10n_cr_fe_primer_error_hacienda_panel(self):
        """Primer detalle de error en la respuesta parseada, para avisos del modal."""
        self.ensure_one()
        filas = self.l10n_cr_fe_datos_respuesta_hacienda_panel().get("filas") or []
        for fila in filas:
            campo = str(fila.get("campo") or "").strip().lower()
            valor = str(fila.get("valor") or "").strip()
            if not valor:
                continue
            if campo.startswith("error") or "rechaz" in campo:
                return valor[:500]
        return ""

    def _l10n_cr_fe_motivo_sin_pdf_panel(self):
        """Texto explicativo cuando no hay PDF en el modal del panel FE."""
        self.ensure_one()
        clave = (self.l10n_cr_fe_clave or "").strip()
        if not clave:
            return _(
                "No hay PDF almacenado: el comprobante aún no fue enviado a Hacienda "
                "o no se generó la clave FE."
            )
        if self.l10n_cr_fe_estado in ("rechazado", "error"):
            detalle = self._l10n_cr_fe_primer_error_hacienda_panel()
            base = _(
                "No hay PDF almacenado para este comprobante rechazado. "
                "Puede generarse desde la factura en Odoo si la clave FE está registrada."
            )
            if detalle:
                return f"{base} {_('Motivo Hacienda:')} {detalle}"
            return base
        return _(
            "No hay PDF almacenado. Tras una emisión aceptada debería generarse "
            "automáticamente; reemita o regenere el PDF desde la factura."
        )

    def _l10n_cr_fe_motivo_sin_xml_envio_panel(self):
        """Texto explicativo cuando no hay XML de envío en el modal del panel FE."""
        self.ensure_one()
        clave = (self.l10n_cr_fe_clave or "").strip()
        if not clave:
            return _(
                "No hay XML de envío: el documento no llegó a enviarse a Hacienda "
                "(fallo local antes del envío o sin clave FE)."
            )
        if self.l10n_cr_fe_estado in ("rechazado", "error"):
            detalle = self._l10n_cr_fe_primer_error_hacienda_panel()
            base = _(
                "No hay XML de envío guardado en Odoo para esta clave. "
                "Si el comprobante fue enviado antes de una actualización del módulo, "
                "el XML puede no haberse persistido; reemita para conservarlo."
            )
            if detalle:
                return f"{base} {_('Motivo Hacienda:')} {detalle}"
            return base
        return _(
            "No hay XML de envío guardado en Odoo. Compruebe el log del último envío "
            "en la factura o reemita el comprobante."
        )

    def l10n_cr_fe_datos_archivos_panel(self):
        """PDF, XML de envío y respuesta Hacienda para el modal del dashboard FE."""
        self.ensure_one()
        pdf_b64 = self.l10n_cr_fe_pdf_factura_electronica or ""
        xml_envio = (self.l10n_cr_fe_xml_envio or "").strip()
        clave = (self.l10n_cr_fe_clave or "").strip()
        consecutivo = (self.l10n_cr_fe_consecutivo or "").strip()
        estado = self.l10n_cr_fe_estado or "na"
        avisos = {}
        if not pdf_b64:
            avisos["pdf"] = self._l10n_cr_fe_motivo_sin_pdf_panel()
        if not xml_envio:
            avisos["xml_envio"] = self._l10n_cr_fe_motivo_sin_xml_envio_panel()
        xml_envio_fmt = self.l10n_cr_fe_formatear_xml(xml_envio) if xml_envio else ""
        respuesta = self.l10n_cr_fe_datos_respuesta_hacienda_panel()
        tiene_respuesta = bool(
            (respuesta.get("texto_respuesta") or "").strip()
            or respuesta.get("filas")
        )
        comprobante_enviado = bool(
            clave
            or estado
            not in (
                "na",
                "pendiente",
                "en_cola",
            )
        )
        pdf_nombre = (
            self.l10n_cr_fe_pdf_factura_electronica_nombre
            or self.l10n_cr_fe_nombre_archivo_hacienda("pdf")
            or ""
        )
        return {
            "pdf_base64": pdf_b64,
            "pdf_nombre": pdf_nombre,
            "tiene_pdf": bool(pdf_b64),
            "xml_envio": xml_envio,
            "xml_envio_formateado": xml_envio_fmt or xml_envio,
            "tiene_xml_envio": bool(xml_envio),
            "consecutivo": consecutivo,
            "clave": clave,
            "estado_fe": estado,
            "comprobante_enviado": comprobante_enviado,
            "avisos": avisos,
            "respuesta_hacienda": respuesta,
            "logs": self._l10n_cr_fe_logs_panel_datos(),
            "tiene_respuesta_hacienda": tiene_respuesta,
        }

    def l10n_cr_fe_resumen_respuesta_hacienda(self):
        """Lista {campo, valor} para mostrar la respuesta de Hacienda en el panel."""
        self.ensure_one()
        return self.l10n_cr_fe_datos_respuesta_hacienda_panel()["filas"]

    def l10n_cr_fe_guardar_xml_envio(self, contenido):
        """Persiste el XML enviado a Hacienda (str o bytes UTF-8).

        Debe llamarse desde el flujo de emisión apenas exista el XML firmado que se enviará
        (o use ``HaciendaClient.enviar(..., move_factura=..., xml_texto_envio_hacienda=...)``).
        """
        self.ensure_one()
        if isinstance(contenido, bytes):
            texto = contenido.decode("utf-8", errors="replace")
        else:
            texto = str(contenido or "")
        self.l10n_cr_fe_xml_envio = texto

    def l10n_cr_fe_guardar_xml_respuesta(self, contenido):
        """Persiste el XML (o texto) de respuesta de Hacienda."""
        self.ensure_one()
        if isinstance(contenido, bytes):
            texto = contenido.decode("utf-8", errors="replace")
        else:
            texto = str(contenido or "")
        self.l10n_cr_fe_xml_respuesta = texto

    def l10n_cr_fe_aplicar_respuesta_tras_envio_hacienda(self, respuesta_hacienda):
        """Guarda la respuesta apenas se reciba del API (JSON, texto o cuerpo HTTP)."""
        from odoo.addons.ae360_fe.cr_fe_services.hacienda.hacienda_client import (
            decodificar_respuesta_xml_hacienda_b64,
            etiqueta_ind_estado_hacienda,
        )

        self.ensure_one()
        bloques = []
        xml_b64 = getattr(respuesta_hacienda, "respuesta_xml_b64", None) or ""
        xml_decodificado = decodificar_respuesta_xml_hacienda_b64(xml_b64)
        if xml_decodificado:
            bloques.append(xml_decodificado[:200000])
        ind_estado = getattr(respuesta_hacienda, "ind_estado", None) or ""
        if ind_estado:
            bloques.append(
                json.dumps(
                    {
                        "indEstado": ind_estado,
                        "indEstadoLegible": etiqueta_ind_estado_hacienda(ind_estado),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        datos_raw = getattr(respuesta_hacienda, "raw", None)
        if datos_raw is not None and not xml_decodificado:
            try:
                bloques.append(json.dumps(datos_raw, ensure_ascii=False, indent=2))
            except (TypeError, ValueError):
                bloques.append(str(datos_raw))
        texto_http = getattr(respuesta_hacienda, "texto_cuerpo_http", None) or ""
        if texto_http.strip() and not datos_raw and not xml_decodificado:
            bloques.append(texto_http.strip()[:200000])
        mensaje = (getattr(respuesta_hacienda, "mensaje_hacienda", None) or "").strip()
        if mensaje and not xml_decodificado and not mensaje.strip().startswith("{"):
            bloques.append(mensaje)
        texto_final = "\n\n---\n\n".join(b for b in bloques if b)
        if not (texto_final or "").strip():
            texto_final = mensaje or ""
        self.l10n_cr_fe_guardar_xml_respuesta(texto_final)

    def l10n_cr_fe_nombre_archivo_hacienda(self, tipo="pdf"):
        """Nombre de archivo según Anexo v4.4 Hacienda CR (clave.pdf, clave.xml, clave_respuesta.xml)."""
        self.ensure_one()
        clave = (self.l10n_cr_fe_clave or "").strip()
        if len(clave) != 50:
            return ""
        tipo_norm = (tipo or "pdf").strip().lower()
        if tipo_norm in ("xml_respuesta", "respuesta_xml", "respuesta"):
            return f"{clave}_respuesta.xml"
        if tipo_norm == "xml":
            return f"{clave}.xml"
        if tipo_norm == "pdf":
            return f"{clave}.pdf"
        return f"{clave}.{tipo_norm.lstrip('.')}"

    def l10n_cr_fe_guardar_pdf_representacion(self, bytes_pdf):
        """Guarda el PDF de representación en el campo binario (sin adjunto ir.attachment)."""
        self.ensure_one()
        if not bytes_pdf:
            raise UserError(_("No hay datos PDF para guardar."))
        nombre = self.l10n_cr_fe_nombre_archivo_hacienda("pdf")
        if not nombre:
            nombre = f"FE-{(self.name or str(self.id)).replace('/', '-')}.pdf"
        self.write(
            {
                "l10n_cr_fe_pdf_factura_electronica": base64.b64encode(bytes_pdf),
                "l10n_cr_fe_pdf_factura_electronica_nombre": nombre,
            }
        )

    def _l10n_cr_fe_obtener_informe_pdf_envio_correo(self):
        """Mismo criterio que el asistente «Enviar factura» (partner / diario / factura con pagos)."""
        self.ensure_one()
        envio = self.env["account.move.send"]
        try:
            accion_informe = envio._get_default_pdf_report_id(self)
        except Exception as exc:  # noqa: BLE001
            raise UserError(
                _("No hay informe PDF por defecto para esta factura (configuración de envío). %s") % exc
            ) from exc
        if not accion_informe or accion_informe.report_type != "qweb-pdf":
            raise UserError(_("El informe PDF de la factura no está disponible o no es QWeb-PDF."))
        return accion_informe

    def _l10n_cr_fe_generar_bytes_pdf_representacion(self):
        """PDF de representación: informe FE (español + QR) si hay clave; si no, informe de correo."""
        self.ensure_one()
        motor = self.env["ir.actions.report"].sudo()
        lang = self._l10n_cr_fe_idioma_pdf_representacion()
        if (self.l10n_cr_fe_clave or "").strip():
            informe = self.env.ref("ae360_fe.action_report_factura_electronica_cr")
            report_name = informe.report_name
        else:
            accion_informe = self._l10n_cr_fe_obtener_informe_pdf_envio_correo()
            report_name = accion_informe.report_name
        try:
            bytes_pdf, _tipo_mime = motor.with_context(lang=lang).with_company(
                self.company_id
            )._render_qweb_pdf(report_name, res_ids=self.ids)
        except Exception as exc:  # noqa: BLE001
            _logger.exception("ae360_fe: error al renderizar PDF FE para move %s", self.id)
            raise UserError(_("No se pudo generar el PDF: %s") % exc) from exc
        return bytes_pdf

    def _l10n_cr_fe_generar_y_guardar_pdf_tras_emision(self):
        """Regenera el PDF con consecutivo, clave y QR tras asignar datos FE."""
        self.ensure_one()
        if not (self.l10n_cr_fe_clave or "").strip():
            return False
        bytes_pdf = self._l10n_cr_fe_generar_bytes_pdf_representacion()
        self.l10n_cr_fe_guardar_pdf_representacion(bytes_pdf)
        return True

    def action_l10n_cr_fe_regenerar_pdf(self):
        """Vuelve a generar y guardar el mismo PDF que usa el envío por correo."""
        for movimiento in self:
            if movimiento.move_type not in ("out_invoice", "out_refund"):
                raise UserError(
                    _("Solo aplica a facturas y notas de crédito de venta para regenerar el PDF FE.")
                )
            bytes_pdf = movimiento._l10n_cr_fe_generar_bytes_pdf_representacion()
            movimiento.l10n_cr_fe_guardar_pdf_representacion(bytes_pdf)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Facturación electrónica"),
                "message": _("PDF de representación FE (consecutivo, clave y QR) actualizado."),
                "type": "success",
                "sticky": False,
            },
        }

    def _l10n_cr_fe_validar_informacion_referencia_nc_nd(self):
        """InformacionReferencia obligatoria en NC/ND (Notas 9 y 10, v4.4)."""
        self.ensure_one()
        if self.move_type == "out_refund":
            origen = self.reversed_entry_id
            if not origen:
                raise UserError(
                    _(
                        "La nota de crédito debe estar vinculada a la factura original "
                        "(botón «Nota de crédito» sobre la factura aceptada por Hacienda)."
                    )
                )
            numero = (
                (origen.l10n_cr_fe_clave or "").strip()
                or (origen.l10n_cr_fe_consecutivo or "").strip()
                or (origen.name or "").strip()
            )
            if not numero:
                raise UserError(
                    _(
                        "La factura de referencia «%s» no tiene clave FE ni consecutivo "
                        "para InformacionReferencia/Numero."
                    )
                    % origen.display_name
                )
            if not (origen.invoice_date or origen.date):
                raise UserError(
                    _("La factura de referencia «%s» no tiene fecha de emisión.")
                    % origen.display_name
                )
            if not self.l10n_cr_codigo_referencia:
                raise UserError(
                    _(
                        "Indique el código de referencia (Nota 9) en la pestaña "
                        "«Facturación Electrónica» (p. ej. 01 anula, 02 corrige monto, "
                        "06 devolución de mercancía)."
                    )
                )
            razon = (self.ref or "").strip()
            if len(razon) < 3:
                raise UserError(
                    _(
                        "La razón de referencia (campo «Referencia» de la nota de crédito) "
                        "debe tener entre 3 y 180 caracteres para InformacionReferencia/Razon."
                    )
                )

    def _l10n_cr_fe_validar_tipo_comprobante_vs_cliente(self):
        """TE solo para tipo 06; FE/ND no para consumidor final (Hacienda CR)."""
        self.ensure_one()
        if self.move_type not in ("out_invoice", "out_refund"):
            return
        tipo = (self.l10n_cr_fe_tipo_comprobante or "").strip()
        partner = self.partner_id.commercial_partner_id
        es_consumidor = partner.l10n_cr_fe_es_consumidor_final()
        if tipo == "04" and not es_consumidor:
            raise UserError(
                _(
                    "El Tiquete Electrónico solo aplica a clientes «No contribuyente» "
                    "(tipo de identificación 06). Seleccione el contacto «Consumidor final» "
                    "o un cliente sin inscripción en Hacienda."
                )
            )
        if tipo in ("01", "02") and es_consumidor:
            raise UserError(
                _(
                    "No puede emitir Factura Electrónica a «Consumidor final» (tipo 06). "
                    "Use ese contacto para Tiquete Electrónico o elija un cliente contribuyente."
                )
            )

    def _l10n_cr_fe_validar_envio_hacienda(self):
        self.ensure_one()
        if self.move_type not in ("out_invoice", "out_refund"):
            raise UserError(_("Solo aplica a facturas y notas de crédito de venta."))
        if self.move_type == "out_refund":
            self._l10n_cr_fe_validar_informacion_referencia_nc_nd()
        if self.state != "posted":
            raise UserError(_("El documento debe estar publicado (registrado)."))
        if not self._l10n_cr_fe_cumple_condicion_pago_emision():
            if self.move_type == "out_refund":
                raise UserError(
                    _(
                        "La nota de crédito debe estar registrada y vinculada a la factura "
                        "original (no use «Pagar»: aplique la NC contra la factura o envíe a "
                        "Hacienda desde Facturación Electrónica)."
                    )
                )
            raise UserError(_("El documento debe estar publicado y pagado para enviar a Hacienda."))
        if not self.company_id.l10n_cr_fe_habilitado:
            raise UserError(_("La facturación electrónica no está habilitada en la compañía."))
        if self.l10n_cr_fe_estado in _ESTADOS_FE_BLOQUEAN_REINTENTO:
            if self.l10n_cr_fe_estado == "rechazado":
                raise UserError(
                    _(
                        "No se puede reintentar: Hacienda rechazó este comprobante. "
                        "Debe anularlo o emitir un documento nuevo (sustitución), no reenviar el mismo."
                    )
                )
            raise UserError(
                _("No se puede reintentar: Hacienda ya aceptó este comprobante (total o parcial).")
            )
        if self.l10n_cr_fe_estado in _ESTADOS_FE_BLOQUEAN_EMISION:
            raise UserError(
                _("El comprobante ya tiene un envío en curso o finalizado (estado: %s).")
                % dict(_ESTADOS_FE).get(self.l10n_cr_fe_estado, self.l10n_cr_fe_estado)
            )
        self._l10n_cr_fe_validar_tipo_comprobante_vs_cliente()
        if not self._l10n_cr_fe_es_candidata_emision_automatica() and self.l10n_cr_fe_estado not in (
            "contingencia",
            "pendiente",
            "na",
        ):
            raise UserError(
                _("Este documento no cumple las condiciones para emitir FE (tipo de comprobante o estado).")
            )

    def _l10n_cr_fe_marcar_pendiente_envio_si_corresponde(self):
        """Estado interno «pendiente» antes de encolar/enviar (p. ej. factura pagada en na)."""
        self.ensure_one()
        if self.l10n_cr_fe_estado == "na":
            self.write({"l10n_cr_fe_estado": "pendiente"})

    def _l10n_cr_fe_ejecutar_envio_hacienda(self):
        from odoo.addons.ae360_fe.cr_fe_services.emission.factura_electronica_venta_emitir import (
            emitir_factura_electronica_venta_pagada,
        )

        self.ensure_one()
        self._l10n_cr_fe_validar_envio_hacienda()
        self._l10n_cr_fe_marcar_pendiente_envio_si_corresponde()
        emitir_factura_electronica_venta_pagada(self)

    def l10n_cr_fe_emitir_con_seguimiento(self):
        """Emisión con pasos y artefactos (modal del panel FE)."""
        self.ensure_one()
        from odoo.addons.ae360_fe.cr_fe_services.emission.emision_fe_seguimiento import (
            emitir_factura_electronica_venta_pagada_con_seguimiento,
        )

        self._l10n_cr_fe_validar_envio_hacienda()
        self._l10n_cr_fe_marcar_pendiente_envio_si_corresponde()
        return emitir_factura_electronica_venta_pagada_con_seguimiento(
            self.with_context(l10n_cr_fe_log_origen=_("Panel FE (manual)"))
        )

    def action_l10n_cr_fe_preparar_reemision_prueba(self):
        """Ambiente pruebas: nuevo intento tras rechazo (nuevo consecutivo/clave)."""
        self.ensure_one()
        if self.company_id.l10n_cr_fe_ambiente != "staging":
            raise UserError(_("Solo disponible en ambiente de pruebas (sandbox)."))
        if self.l10n_cr_fe_estado != "rechazado":
            raise UserError(_("Solo aplica a comprobantes rechazados por Hacienda."))
        if self.state != "posted" or not self._l10n_cr_fe_cumple_condicion_pago_emision():
            raise UserError(_("El documento debe estar publicado y listo para emisión FE."))
        self.write(
            {
                "l10n_cr_fe_estado": "pendiente",
                "l10n_cr_fe_mensaje_hacienda": False,
                "l10n_cr_fe_xml_envio": False,
                "l10n_cr_fe_xml_respuesta": False,
                "l10n_cr_fe_clave": False,
                "l10n_cr_fe_consecutivo": False,
                "l10n_cr_fe_fecha_envio": False,
                "l10n_cr_fe_correo_estado": "na",
                "l10n_cr_fe_correo_mensaje": False,
                "l10n_cr_fe_correo_fecha": False,
            }
        )
        return True

    def action_l10n_cr_fe_devolver_a_cola(self):
        """Devuelve a «pendiente» un documento que falló antes de llegar a Hacienda."""
        devueltas = 0
        omitidas = []
        for factura in self:
            try:
                if not factura._l10n_cr_fe_puede_devolver_a_cola():
                    raise UserError(
                        _(
                            "%s: solo puede devolverse a cola si no se envió XML a Hacienda."
                        )
                        % (factura.name or factura.id)
                    )
                factura.write({"l10n_cr_fe_estado": "pendiente"})
                devueltas += 1
            except UserError as exc:
                omitidas.append(str(exc))
        mensaje = _("Devueltos a cola (pendiente): %s.") % devueltas
        if omitidas:
            mensaje += "\n" + "\n".join(omitidas[:8])
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Facturación electrónica"),
                "message": mensaje,
                "type": "warning" if omitidas else "success",
                "sticky": bool(omitidas),
            },
        }

    def action_l10n_cr_fe_marcar_pendiente_envio(self):
        """Solo corrige el estado FE a «pendiente» (sin llamar a Hacienda)."""
        return self.action_l10n_cr_fe_devolver_a_cola()

    def action_l10n_cr_fe_aplicar_situacion_y_reconstruir_clave(self):
        """
        Recalcula Clave/Consecutivo con la situación FE seleccionada, antes del envío.
        No aplica si ya existe XML de envío a Hacienda.
        """
        self.ensure_one()
        if self.move_type not in ("out_invoice", "out_refund"):
            raise UserError(_("Solo aplica a facturas y notas de crédito de venta."))
        if self.state != "posted":
            raise UserError(_("El documento debe estar publicado para reconstruir clave FE."))
        if not self._l10n_cr_fe_sin_envio_hacienda():
            raise UserError(
                _(
                    "No se puede reconstruir la clave: el comprobante ya tiene XML de envío "
                    "registrado en Hacienda."
                )
            )
        if self.l10n_cr_fe_estado in _ESTADOS_FE_BLOQUEAN_REINTENTO:
            raise UserError(
                _(
                    "No se puede reconstruir la clave en estado «%(estado)s». "
                    "Para documentos aceptados o rechazados debe emitir un comprobante nuevo."
                )
                % {"estado": dict(_ESTADOS_FE).get(self.l10n_cr_fe_estado, self.l10n_cr_fe_estado)}
            )

        from odoo.addons.ae360_fe.cr_fe_services.xml_core.key_generator import KeyGenerator

        tipo_doc = (self.l10n_cr_fe_tipo_comprobante or "").strip()
        if not tipo_doc:
            raise UserError(_("No se pudo determinar el tipo de comprobante FE para reconstruir la clave."))
        situacion = (self.l10n_cr_fe_situacion_comprobante or "1").strip()[:1]
        if situacion not in dict(_SITUACIONES_COMPROBANTE_FE):
            situacion = "1"

        compania = self.company_id.sudo()
        consecutivo_actual = (self.l10n_cr_fe_consecutivo or "").strip()
        sucursal_rec, caja_rec = self._l10n_cr_fe_resolver_sucursal_caja()
        sucursal = int(sucursal_rec.numero or 1)
        terminal = int(caja_rec.numero or 1)
        numero_secuencial = None
        if (
            len(consecutivo_actual) == 20
            and consecutivo_actual.isdigit()
            and consecutivo_actual[8:10] == tipo_doc
        ):
            sucursal = int(consecutivo_actual[:3])
            terminal = int(consecutivo_actual[3:8])
            numero_secuencial = int(consecutivo_actual[10:20])
        if numero_secuencial is None:
            numero_secuencial = int(compania._l10n_cr_fe_next_sequence(tipo_doc, caja=caja_rec))

        generador = KeyGenerator()
        clave, consecutivo = generador.generar(
            compania.vat or "",
            tipo_doc,
            numero_secuencial,
            sucursal=sucursal,
            terminal=terminal,
            tipo_cedula_emisor=(compania.l10n_cr_fe_cedula_tipo or "02"),
            situacion=situacion,
        )

        nuevo_estado = self.l10n_cr_fe_estado or "na"
        if situacion in ("2", "3") and nuevo_estado in ("na", "pendiente", "error", "contingencia"):
            nuevo_estado = "contingencia"
        elif situacion == "1" and nuevo_estado == "contingencia":
            nuevo_estado = "pendiente"

        self.write(
            {
                "l10n_cr_fe_estado": nuevo_estado,
                "l10n_cr_fe_clave": clave,
                "l10n_cr_fe_consecutivo": consecutivo,
                "l10n_cr_fe_fecha_envio": False,
                "l10n_cr_fe_pdf_factura_electronica": False,
                "l10n_cr_fe_pdf_factura_electronica_nombre": False,
            }
        )
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Facturación electrónica"),
                "message": _(
                    "Se aplicó la situación %(sit)s y se reconstruyeron Clave/Consecutivo FE."
                )
                % {"sit": dict(_SITUACIONES_COMPROBANTE_FE).get(situacion, situacion)},
                "type": "success",
                "sticky": False,
            },
        }

    def action_l10n_cr_fe_encolar_y_enviar(self):
        """Marca pendiente (si aplica) y envía a Hacienda los documentos seleccionados."""
        self._l10n_cr_fe_recuperar_en_cola_estancados()
        enviadas = 0
        omitidas = []
        ctx_lote = self._l10n_cr_fe_contexto_emision_lote(_("Cola FE (manual)"))
        for factura in self:
            try:
                with self.env.cr.savepoint():
                    factura.with_context(**ctx_lote)._l10n_cr_fe_ejecutar_envio_hacienda()
                enviadas += 1
            except UserError as exc:
                omitidas.append("%s: %s" % (factura.name or factura.id, exc))
            except Exception as exc:  # noqa: BLE001
                _logger.exception("ae360_fe: fallo envío FE masivo (id=%s)", factura.id)
                omitidas.append("%s: %s" % (factura.name or factura.id, exc))
        mensaje = _("Enviados o encolados: %s.") % enviadas
        if omitidas:
            mensaje += "\n" + "\n".join(omitidas[:8])
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Facturación electrónica"),
                "message": mensaje,
                "type": "warning" if omitidas and not enviadas else ("warning" if omitidas else "success"),
                "sticky": bool(omitidas),
            },
        }

    def action_fe_reintentar(self):
        for factura in self:
            factura._l10n_cr_fe_ejecutar_envio_hacienda()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Facturación electrónica"),
                "message": _("Se ejecutó el envío a Hacienda. Revise estado y mensaje en la factura."),
                "type": "success",
                "sticky": False,
            },
        }

    @api.model
    def _l10n_cr_fe_dominio_polling_respuesta_hacienda(self):
        """Comprobantes enviados a Hacienda sin respuesta final o sin XML guardado."""
        return [
            ("move_type", "in", ["out_invoice", "out_refund"]),
            ("l10n_cr_fe_clave", "!=", False),
            ("l10n_cr_fe_fecha_envio", "!=", False),
            ("company_id.l10n_cr_fe_habilitado", "=", True),
            "|",
            "|",
            ("l10n_cr_fe_estado", "in", ["enviado", "procesando"]),
            ("l10n_cr_fe_xml_respuesta", "=", False),
            ("l10n_cr_fe_xml_respuesta", "=", ""),
        ]

    @api.model
    def action_fe_polling(self, limit=50):
        """Consulta GET /recepción/v1/recepcion/{clave} (pendientes y sin respuesta XML)."""
        pendientes = self.search(
            self._l10n_cr_fe_dominio_polling_respuesta_hacienda(),
            limit=limit,
            order="l10n_cr_fe_fecha_envio asc, id asc",
        )
        consultados = 0
        actualizados = 0
        for move in pendientes:
            try:
                estado_prev = move.l10n_cr_fe_estado
                xml_prev = (move.l10n_cr_fe_xml_respuesta or "").strip()
                move.with_context(
                    l10n_cr_fe_log_origen=_("Polling automático"),
                )._l10n_cr_fe_consultar_estado_hacienda()
                consultados += 1
                if (
                    move.l10n_cr_fe_estado != estado_prev
                    or (move.l10n_cr_fe_xml_respuesta or "").strip() != xml_prev
                ):
                    actualizados += 1
            except Exception as exc:  # noqa: BLE001
                _logger.error("Error en polling FE de %s: %s", move.l10n_cr_fe_clave, exc)
        return {"consultados": consultados, "actualizados": actualizados}

    def action_l10n_cr_fe_consultar_respuesta_hacienda(self):
        """Consulta manual GET recepción/{clave} para el comprobante."""
        for move in self:
            if not (move.l10n_cr_fe_clave or "").strip():
                raise UserError(_("No hay clave FE para consultar en Hacienda."))
            move.with_context(
                l10n_cr_fe_log_origen=_("Consulta manual (formulario)"),
            )._l10n_cr_fe_consultar_estado_hacienda()
        return True

    def _l10n_cr_fe_consultar_estado_hacienda(self):
        """GET recepción/{clave}: actualiza estado, mensaje y respuesta almacenada."""
        from odoo.addons.ae360_fe.cr_fe_services.hacienda.hacienda_client import (
            HaciendaClient,
            mapear_ind_estado_hacienda_a_fe,
        )

        self.ensure_one()
        compania = self.company_id.sudo()
        clave = (self.l10n_cr_fe_clave or "").strip()
        if not clave:
            return False
        if not compania.l10n_cr_fe_habilitado:
            return False
        cliente = HaciendaClient(
            usuario=compania.l10n_cr_fe_usuario_atv,
            contrasena=compania.l10n_cr_fe_contrasena_atv,
            ambiente=compania.l10n_cr_fe_ambiente,
            timeout=int(compania.l10n_cr_fe_timeout or 30),
            cookie_header=compania.l10n_cr_fe_waf_cookie,
        )
        origen_log = (self.env.context.get("l10n_cr_fe_log_origen") or _("Consulta Hacienda")).strip()
        lineas_consulta = [
            _("Clave: %s") % clave,
            _("Ambiente: %s") % (compania.l10n_cr_fe_ambiente or ""),
            _("Timeout: %s s") % int(compania.l10n_cr_fe_timeout or 30),
        ]
        respuesta = cliente.consultar_recepcion(clave)
        self.l10n_cr_fe_aplicar_respuesta_tras_envio_hacienda(respuesta)
        ind = getattr(respuesta, "ind_estado", "") or ""
        mensaje = (respuesta.mensaje_hacienda or "").strip()
        lineas_consulta.append(_("Indicador Hacienda: %s") % (ind or "—"))
        if mensaje:
            lineas_consulta.append(_("Mensaje: %s") % mensaje[:2000])
        if ind in ("no_encontrado", "timeout", "sin_conexion", "error_hacienda"):
            if ind == "no_encontrado" and not mensaje:
                mensaje = _("Aún no hay respuesta en recepción Hacienda.")
            elif ind == "sin_conexion" and not mensaje:
                mensaje = _("Sin conexión al consultar recepción Hacienda.")
            if mensaje:
                self.write({"l10n_cr_fe_mensaje_hacienda": mensaje[:10000]})
            lineas_consulta.append(_("Resultado: sin actualizar estado (consulta incompleta o error)."))
            self._l10n_cr_fe_log_consulta_hacienda_evento(lineas_consulta, origen=origen_log)
            return False
        nuevo_estado = mapear_ind_estado_hacienda_a_fe(ind) or self.l10n_cr_fe_estado
        resumen_corto = self._l10n_cr_fe_resumen_mensaje_hacienda_corto(respuesta)
        lineas_consulta.append(_("Estado FE: %s") % nuevo_estado)
        if resumen_corto:
            lineas_consulta.append(_("Resumen: %s") % resumen_corto[:2000])
        self.write(
            {
                "l10n_cr_fe_estado": nuevo_estado,
                "l10n_cr_fe_mensaje_hacienda": (resumen_corto or mensaje)[:10000],
            }
        )
        self._l10n_cr_fe_log_consulta_hacienda_evento(lineas_consulta, origen=origen_log)
        if nuevo_estado in ("aceptado", "aceptado_par") and (self.l10n_cr_fe_clave or "").strip():
            try:
                self._l10n_cr_fe_generar_y_guardar_pdf_tras_emision()
            except Exception as exc:  # noqa: BLE001
                _logger.warning("ae360_fe: PDF tras consulta Hacienda (move %s): %s", self.id, exc)
        return nuevo_estado not in ("enviado", "procesando")

    def _l10n_cr_fe_esperar_y_consultar_respuesta(self, espera_segundos=30):
        """Espera y consulta recepción Hacienda (emisión síncrona tras envío)."""
        import time

        self.ensure_one()
        if self.l10n_cr_fe_estado not in ("enviado", "procesando"):
            return False
        if not (self.l10n_cr_fe_clave or "").strip():
            return False
        espera = max(0, min(int(espera_segundos or 30), 120))
        if espera:
            time.sleep(espera)
        return self._l10n_cr_fe_consultar_estado_hacienda()


    def action_force_recompute_totals(self):
        """Recalcula términos de pago, impuestos y cantidad por pagar en borrador."""
        draft = self.filtered(lambda m: m.state == "draft" and m.is_invoice(True))
        for move in draft:
            container = {"records": move}
            with move._sync_dynamic_lines(container):
                pass
        return True

    def action_fe_reintentar_contingencia(self):
        return True
