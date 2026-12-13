# -*- coding: utf-8 -*-
"""
fe.reception — Modelo principal de recepción de comprobantes electrónicos CR.

Centraliza todos los documentos recibidos de proveedores, independientemente
de su canal de entrada (API Hacienda, correo IMAP o carga manual).

Flujo:
  1. Documento recibido (cualquier canal) → estado 'nuevo'
  2. Sistema intenta crear factura de proveedor en borrador → estado 'borrador'
  3. Contador revisa y acepta o rechaza → estado 'aceptado' / 'rechazado'
  4. Se envía MensajeReceptor a Hacienda → estado 'respondido'
"""

from __future__ import annotations

import base64
import logging
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_log = logging.getLogger(__name__)

ESTADOS_RECEPCION = [
    ("nuevo",      "Nuevo"),
    ("borrador",   "Factura en borrador"),
    ("aceptado",   "Aceptado"),
    ("aceptado_p", "Aceptado parcialmente"),
    ("rechazado",  "Rechazado"),
    ("respondido", "Respondido a Hacienda"),
    ("error",      "Error"),
]

CANAL_ORIGEN = [
    ("api",    "API Hacienda (pull)"),
    ("correo", "Correo electrónico"),
    ("manual", "Carga manual"),
]


class FeReception(models.Model):
    _name = "fe.reception"
    _description = "Recepción de Comprobantes Electrónicos CR"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "fecha_emision desc"
    _rec_name = "clave"

    _sql_constraints = [
        (
            "fe_reception_clave_company_unique",
            "unique(clave, company_id)",
            "Ya existe un registro de recepción con esta clave para la misma compañía.",
        ),
    ]

    # ------------------------------------------------------------------
    # Identificación del documento recibido
    # ------------------------------------------------------------------

    clave = fields.Char(
        string="Clave numérica (50d)",
        required=True,
        index=True,
        copy=False,
        tracking=True,
    )
    consecutivo_emisor = fields.Char(string="Consecutivo emisor", copy=False)
    tipo_comprobante = fields.Char(string="Tipo", size=2, help="01=FE, 02=ND, 03=NC, 08=FEC, 09=REP")
    fecha_emision = fields.Datetime(string="Fecha emisión")
    fecha_recepcion = fields.Datetime(string="Fecha recepción", default=fields.Datetime.now)
    fecha_limite_respuesta = fields.Date(
        string="Límite de respuesta",
        compute="_compute_fecha_limite",
        store=True,
        help="Fecha máxima para aceptar o rechazar. Hacienda permite 8 días.",
    )
    dias_para_responder = fields.Integer(
        string="Días restantes",
        compute="_compute_dias_restantes",
    )
    dias_transcurridos_tras_vencimiento_plazo = fields.Integer(
        string="Días transcurridos tras vencer el plazo Hacienda",
        compute="_compute_dias_restantes",
        help="Solo positivo si la fecha límite de respuesta ya pasó; para textos de alerta en formulario.",
    )

    # ------------------------------------------------------------------
    # Emisor (proveedor)
    # ------------------------------------------------------------------

    emisor_nombre = fields.Char(string="Nombre emisor")
    emisor_cedula_tipo = fields.Char(string="Tipo cédula emisor", size=2)
    emisor_cedula_numero = fields.Char(string="Cédula emisor", index=True)
    emisor_correo = fields.Char(string="Correo emisor")
    partner_id = fields.Many2one(
        "res.partner",
        string="Proveedor Odoo",
        compute="_compute_partner",
        store=True,
        help="Proveedor en Odoo que coincide con la cédula del emisor.",
    )
    partner_sin_mapear = fields.Boolean(
        compute="_compute_partner",
        store=True,
        string="Sin proveedor en Odoo",
    )

    # ------------------------------------------------------------------
    # Receptor (nosotros)
    # ------------------------------------------------------------------

    receptor_cedula_numero = fields.Char(string="Cédula receptor")
    receptor_actividad = fields.Char(string="Actividad económica receptor")
    company_id = fields.Many2one(
        "res.company",
        string="Compañía",
        default=lambda self: self.env.company,
        required=True,
    )

    # ------------------------------------------------------------------
    # Montos
    # ------------------------------------------------------------------

    total_impuesto = fields.Float(string="Total impuesto", digits=(16, 2))
    total_comprobante = fields.Float(string="Total comprobante", digits=(16, 2))
    total_comprobante_crc = fields.Float(
        string="Total equivalente CRC",
        digits=(16, 2),
        compute="_compute_total_comprobante_crc",
        store=True,
    )
    codigo_moneda = fields.Char(string="Moneda", size=3, default="CRC")
    tipo_cambio = fields.Float(string="Tipo de cambio", digits=(16, 5), default=1.0)

    # ------------------------------------------------------------------
    # Estado y canal
    # ------------------------------------------------------------------

    estado = fields.Selection(
        ESTADOS_RECEPCION,
        string="Estado",
        default="nuevo",
        tracking=True,
        index=True,
    )
    canal_origen = fields.Selection(CANAL_ORIGEN, string="Canal de entrada", default="manual")
    detectado_api = fields.Boolean(
        string="Detectado vía API Hacienda",
        copy=False,
        readonly=True,
    )
    api_sync_at = fields.Datetime(
        string="Última sincronización API",
        copy=False,
        readonly=True,
    )
    respuesta_enviada = fields.Selection(
        [("1", "Aceptado"), ("2", "Aceptado parcial"), ("3", "Rechazado")],
        string="Respuesta enviada",
    )
    mensaje_respuesta = fields.Text(string="Motivo de respuesta")
    fecha_respuesta = fields.Datetime(string="Fecha de respuesta")
    consecutivo_receptor = fields.Char(
        string="Consecutivo receptor (MensajeReceptor)",
        copy=False,
    )
    auto_respuesta_aplicada = fields.Boolean(
        string="Auto-respuesta aplicada",
        readonly=True,
        copy=False,
    )
    auto_respuesta_politica = fields.Selection(
        [
            ("accept", "Aceptar"),
            ("accept_partial", "Aceptar parcialmente"),
            ("reject", "Rechazar"),
        ],
        string="Política automática aplicada",
        readonly=True,
        copy=False,
    )
    auto_respuesta_fecha = fields.Datetime(
        string="Fecha auto-respuesta",
        readonly=True,
        copy=False,
    )
    auto_respuesta_detalle = fields.Char(
        string="Detalle auto-respuesta",
        readonly=True,
        copy=False,
    )

    # ------------------------------------------------------------------
    # XMLs
    # ------------------------------------------------------------------

    xml_comprobante = fields.Binary(string="XML del comprobante", attachment=True)
    xml_comprobante_fname = fields.Char(compute="_compute_xml_fname")
    xml_mensaje_receptor = fields.Binary(string="XML MensajeReceptor enviado", attachment=True)
    xml_mensaje_receptor_fname = fields.Char(
        string="Nombre XML MensajeReceptor",
        compute="_compute_xml_mensaje_receptor_fname",
    )
    xml_respuesta_mensaje_receptor = fields.Binary(
        string="XML respuesta MensajeReceptor",
        attachment=True,
    )
    xml_respuesta_mensaje_receptor_fname = fields.Char(
        string="Nombre XML respuesta MensajeReceptor",
        compute="_compute_xml_mensaje_receptor_fname",
    )

    # ------------------------------------------------------------------
    # Relación con factura de proveedor creada
    # ------------------------------------------------------------------

    move_id = fields.Many2one(
        "account.move",
        string="Factura de proveedor",
        copy=False,
        readonly=True,
    )

    # ------------------------------------------------------------------
    # Referencia (para NC, ND)
    # ------------------------------------------------------------------

    referencia_tipo = fields.Char(string="Tipo doc. referencia")
    referencia_numero = fields.Char(string="Número referencia")
    referencia_razon = fields.Char(string="Razón referencia")

    # ------------------------------------------------------------------
    # Computes
    # ------------------------------------------------------------------

    @api.depends("fecha_emision")
    def _compute_fecha_limite(self):
        for rec in self:
            if rec.fecha_emision:
                rec.fecha_limite_respuesta = rec.fecha_emision.date() + timedelta(days=8)
            else:
                rec.fecha_limite_respuesta = False

    @api.depends("fecha_limite_respuesta")
    def _compute_dias_restantes(self):
        hoy = date.today()
        for rec in self:
            if rec.fecha_limite_respuesta:
                dias = (rec.fecha_limite_respuesta - hoy).days
                rec.dias_para_responder = dias
                rec.dias_transcurridos_tras_vencimiento_plazo = -dias if dias < 0 else 0
            else:
                rec.dias_para_responder = 0
                rec.dias_transcurridos_tras_vencimiento_plazo = 0

    @api.depends("total_comprobante", "codigo_moneda", "tipo_cambio")
    def _compute_total_comprobante_crc(self):
        for rec in self:
            if not rec.total_comprobante:
                rec.total_comprobante_crc = 0.0
            elif (rec.codigo_moneda or "CRC") == "CRC":
                rec.total_comprobante_crc = rec.total_comprobante
            else:
                rec.total_comprobante_crc = rec.total_comprobante * (rec.tipo_cambio or 1.0)

    @api.depends("emisor_cedula_numero")
    def _compute_partner(self):
        for rec in self:
            if not rec.emisor_cedula_numero:
                rec.partner_id = False
                rec.partner_sin_mapear = False
                continue
            partner = self.env["res.partner"].search(
                [("vat", "=", rec.emisor_cedula_numero)], limit=1
            )
            rec.partner_id = partner
            rec.partner_sin_mapear = not bool(partner)

    @api.depends("clave")
    def _compute_xml_fname(self):
        for rec in self:
            rec.xml_comprobante_fname = f"FE_{rec.clave or 'doc'}.xml"

    @api.depends("clave", "consecutivo_receptor")
    def _compute_xml_mensaje_receptor_fname(self):
        for rec in self:
            clave = (rec.clave or "").strip()
            consecutivo = (rec.consecutivo_receptor or "").strip()
            if len(clave) == 50 and len(consecutivo) == 20:
                base = f"{clave}-{consecutivo}"
                rec.xml_mensaje_receptor_fname = f"{base}.xml"
                rec.xml_respuesta_mensaje_receptor_fname = f"{base}_respuesta.xml"
            else:
                rec.xml_mensaje_receptor_fname = "mensaje_receptor.xml"
                rec.xml_respuesta_mensaje_receptor_fname = "mensaje_receptor_respuesta.xml"

    @api.model
    def _digits_only(self, value: str) -> str:
        return re.sub(r"[^0-9]", "", value or "")

    @api.model
    def _find_company_by_identification(self, numero_identificacion: str):
        numero_norm = self._digits_only(numero_identificacion)
        if not numero_norm:
            return self.env.company

        for company in self.env["res.company"].search([]):
            if self._digits_only(company.vat) == numero_norm:
                return company
        return self.env.company

    @api.model
    def _parse_datetime_safe(self, value: str):
        """Parsea ISO-8601 (p. ej. FechaEmision con offset CR) a naive UTC para fields.Datetime."""
        if not value:
            return False
        try:
            from datetime import datetime, timezone

            texto = (value or "").strip()
            # fromisoformat en Python 3.11+ acepta "2018-10-18T10:20:49-06:00"
            if texto.endswith("Z"):
                texto = texto[:-1] + "+00:00"
            fecha_hora = datetime.fromisoformat(texto)
            if fecha_hora.tzinfo is not None:
                fecha_hora = fecha_hora.astimezone(timezone.utc).replace(tzinfo=None)
            return fecha_hora
        except Exception:
            return False

    @api.model
    def _infer_tipo_comprobante(self, clave: str) -> str:
        if not clave or len(clave) != 50:
            return ""
        from odoo.addons.ae360_fe.cr_fe_services.xml_core.key_generator import KeyGenerator

        try:
            consecutivo = KeyGenerator.describir_clave(clave)["consecutivo"]
            return KeyGenerator.describir_consecutivo(consecutivo)["tipo"]
        except Exception:
            return ""

    @api.model
    def _prepare_vals_from_xml_doc(self, doc, xml_bytes: bytes, canal: str) -> dict:
        company = self._find_company_by_identification(doc.receptor_cedula_numero)
        vals = {
            "clave": doc.clave,
            "consecutivo_emisor": doc.consecutivo,
            "tipo_comprobante": doc.tipo_comprobante,
            "emisor_nombre": doc.emisor_nombre,
            "emisor_cedula_tipo": doc.emisor_cedula_tipo,
            "emisor_cedula_numero": doc.emisor_cedula_numero,
            "emisor_correo": doc.emisor_correo,
            "receptor_cedula_numero": doc.receptor_cedula_numero,
            "receptor_actividad": doc.receptor_actividad,
            "total_impuesto": float(doc.total_impuesto),
            "total_comprobante": float(doc.total_comprobante),
            "codigo_moneda": doc.codigo_moneda,
            "tipo_cambio": float(doc.tipo_cambio),
            "xml_comprobante": base64.b64encode(xml_bytes),
            "company_id": company.id,
            "canal_origen": canal,
        }

        if doc.fecha_emision:
            fecha_emision = self._parse_datetime_safe(doc.fecha_emision)
            if fecha_emision:
                vals["fecha_emision"] = fecha_emision

        return vals

    @api.model
    def _prepare_vals_from_api_item(self, item, company) -> dict:
        emisor = item.emisor or {}
        receptor = item.receptor or {}
        return {
            "clave": item.clave,
            "consecutivo_emisor": self._infer_tipo_comprobante(item.clave) and item.clave[21:41] or "",
            "tipo_comprobante": self._infer_tipo_comprobante(item.clave),
            "fecha_emision": self._parse_datetime_safe(item.fecha),
            "emisor_nombre": emisor.get("nombre", ""),
            "emisor_cedula_tipo": emisor.get("tipoIdentificacion", ""),
            "emisor_cedula_numero": emisor.get("numeroIdentificacion", ""),
            "receptor_cedula_numero": receptor.get("numeroIdentificacion", ""),
            "company_id": company.id,
            "canal_origen": "api",
            "detectado_api": True,
            "api_sync_at": fields.Datetime.now(),
            "estado": "nuevo",
        }

    @api.model
    def _write_missing_or_changed(self, record, vals: dict, *, preserve_fields=None):
        preserve_fields = set(preserve_fields or [])
        write_vals = {}
        for field_name, new_value in vals.items():
            if field_name in preserve_fields:
                continue
            current_value = record[field_name]
            field = record._fields[field_name]
            if field.type == "many2one":
                current_value = current_value.id or False
            if record._fields[field_name].type == "binary":
                if new_value and current_value != new_value:
                    write_vals[field_name] = new_value
                continue
            if not current_value or current_value != new_value:
                write_vals[field_name] = new_value
        if write_vals:
            record.write(write_vals)
        return write_vals

    def _evaluar_auto_respuesta(self):
        self.ensure_one()
        from odoo.addons.ae360_fe.cr_fe_services import evaluar_respuesta_automatica

        company = self.company_id
        partner = self.partner_id
        return evaluar_respuesta_automatica(
            enabled=bool(company.l10n_ae360_fe_reception_auto_enabled),
            state=self.estado or "nuevo",
            has_xml=bool(self.xml_comprobante),
            mapped_partner=bool(partner),
            only_mapped_partner=bool(company.l10n_ae360_fe_reception_auto_only_mapped_partner),
            company_policy=company.l10n_ae360_fe_reception_auto_default_policy or "manual",
            partner_policy=(partner.l10n_ae360_fe_reception_auto_policy if partner else "inherit"),
            total_amount_crc=float(self.total_comprobante_crc or 0.0),
            company_max_amount_crc=float(company.l10n_ae360_fe_reception_auto_max_amount_crc or 0.0),
            partner_max_amount_crc=float(partner.l10n_ae360_fe_reception_auto_max_amount_crc or 0.0) if partner else 0.0,
            company_reason_accept=company.l10n_ae360_fe_reception_auto_reason_accept or "",
            company_reason_partial=company.l10n_ae360_fe_reception_auto_reason_partial or "",
            company_reason_reject=company.l10n_ae360_fe_reception_auto_reason_reject or "",
            partner_reason=(partner.l10n_ae360_fe_reception_auto_reason if partner else "") or "",
        )

    def _auto_responder_si_aplica(self, trigger: str = "") -> bool:
        self.ensure_one()
        if self.respuesta_enviada or self.estado == "respondido":
            return False
        if self._plazo_hacienda_esta_vencido():
            _log.info(
                "Auto-respuesta omitida: plazo Hacienda vencido (clave=%s)",
                self.clave,
            )
            return False

        decision = self._evaluar_auto_respuesta()
        if not decision.apply:
            return False

        try:
            self._enviar_mensaje_receptor(decision.tipo_hacienda, decision.motivo)
        except Exception as exc:
            detail = (
                _("Fallo la auto-respuesta (%s): %s") % (decision.policy, exc)
                if trigger
                else _("Fallo la auto-respuesta: %s") % exc
            )
            self.auto_respuesta_detalle = detail
            _log.warning("Auto-respuesta FE falló para %s: %s", self.clave, exc)
            return False

        self.write(
            {
                "auto_respuesta_aplicada": True,
                "auto_respuesta_politica": decision.policy,
                "auto_respuesta_fecha": fields.Datetime.now(),
                "auto_respuesta_detalle": (
                    _("Aplicada automáticamente por %s.") % trigger
                    if trigger
                    else _("Aplicada automáticamente.")
                ),
            }
        )
        self.message_post(
            body=_("Auto-respuesta aplicada automáticamente. Política: %s.") % decision.policy
        )
        return True

    # ------------------------------------------------------------------
    # Creación desde canal API (pull de Hacienda)
    # ------------------------------------------------------------------

    @api.model
    def crear_desde_xml(self, xml_bytes: bytes, canal: str = "manual") -> "FeReception":
        """
        Crea o actualiza un registro de recepción a partir de XML v4.4.

        Si ya existe un registro con la misma clave, no crea duplicado.

        Args:
            xml_bytes: Contenido del XML del comprobante.
            canal: "api", "correo" o "manual".

        Returns:
            Registro fe.reception creado o existente.
        """
        from odoo.addons.ae360_fe.cr_fe_services import XMLParser
        parser = XMLParser()
        doc = parser.parsear(xml_bytes)

        if doc.errores_parse:
            _log.error("Error parseando XML recibido: %s", doc.errores_parse)
            raise UserError(
                _("El XML no es válido: %s") % "; ".join(doc.errores_parse)
            )

        compania_receptor = self._find_company_by_identification(doc.receptor_cedula_numero)
        if compania_receptor.l10n_cr_fe_validar_xml_xsd:
            try:
                from lxml.etree import DocumentInvalid, XMLSyntaxError

                from odoo.addons.ae360_fe.cr_fe_services import ErrorValidacionReglasHacienda
                from odoo.addons.ae360_fe.cr_fe_services.xsd.xsd_validator import (
                    validar_xml_auto_por_contenido,
                )

                contexto_fe = compania_receptor.env[
                    "ae360.fe.validacion.contexto"
                ].construir_contexto_validacion_fe_v44()
                validar_xml_auto_por_contenido(
                    xml_bytes,
                    obligatorio=False,
                    contexto_validacion_fe=contexto_fe,
                )
            except FileNotFoundError:
                _log.info("Recepción FE: validación XSD omitida (esquemas no descargados).")
            except (DocumentInvalid, XMLSyntaxError, ErrorValidacionReglasHacienda) as exc:
                raise UserError(
                    _("El XML recibido no cumple el esquema XSD v4.4 o las reglas de encabezado Hacienda:\n%s")
                    % str(exc)
                ) from exc

        existente = self.search([("clave", "=", doc.clave)], limit=1)
        vals = self._prepare_vals_from_xml_doc(doc, xml_bytes, canal)
        if existente:
            self._write_missing_or_changed(
                existente,
                vals,
                preserve_fields={"estado", "fecha_recepcion"},
            )
            if canal != "api" and existente.canal_origen == "api":
                existente.canal_origen = canal
            existente.message_post(
                body=_("Se actualizó el comprobante con el XML recibido por %s.") % canal
            )
            if not existente.move_id and existente.xml_comprobante and existente.partner_id:
                existente._crear_factura_proveedor()
            existente._auto_responder_si_aplica(trigger=f"xml_{canal}")
            return existente

        vals["estado"] = "nuevo"

        rec = self.create(vals)

        # Intentar crear factura de proveedor automáticamente
        if not rec.partner_sin_mapear:
            rec._crear_factura_proveedor()
        rec._auto_responder_si_aplica(trigger=f"xml_{canal}")

        return rec

    @api.model
    def crear_desde_resumen_api(self, item, company=None) -> "FeReception":
        """
        Crea o actualiza un registro desde el resumen oficial de `/comprobantes`.

        El endpoint oficial no expone el XML completo, por lo que este flujo
        registra el documento y deja el XML pendiente de enriquecer por correo o
        carga manual antes de crear la factura o responder a Hacienda.
        """
        company = company or self._find_company_by_identification(
            (item.receptor or {}).get("numeroIdentificacion", "")
        )
        vals = self._prepare_vals_from_api_item(item, company)
        existente = self.search([("clave", "=", item.clave)], limit=1)

        if existente:
            self._write_missing_or_changed(
                existente,
                vals,
                preserve_fields={"canal_origen", "estado", "fecha_recepcion"},
            )
            if not existente.detectado_api:
                existente.detectado_api = True
            existente.api_sync_at = fields.Datetime.now()
            return existente

        rec = self.create(vals)
        rec.message_post(
            body=_(
                "Documento detectado desde el resumen API de Hacienda. "
                "Queda pendiente adjuntar el XML completo para crear la factura "
                "de proveedor o enviar MensajeReceptor."
            )
        )
        return rec

    # ------------------------------------------------------------------
    # Creación automática de factura de proveedor
    # ------------------------------------------------------------------

    def _crear_factura_proveedor(self):
        """
        Crea una factura de proveedor en borrador en account.move
        a partir de los datos del comprobante recibido.
        """
        self.ensure_one()
        if self.move_id:
            return
        if not self.xml_comprobante:
            raise UserError(
                _(
                    "Este registro todavía no tiene el XML del comprobante. "
                    "Adjúntelo por correo o con 'Subir XML manualmente' antes "
                    "de crear la factura de proveedor."
                )
            )

        if not self.partner_id:
            self.message_post(
                body=_("⚠️ No se encontró proveedor con cédula %s. Cree el proveedor manualmente.")
                % self.emisor_cedula_numero
            )
            return

        # Parsear líneas del XML para crear las líneas de la factura
        from odoo.addons.ae360_fe.cr_fe_services import XMLParser

        xml_bytes = base64.b64decode(self.xml_comprobante)
        doc = XMLParser().parsear(xml_bytes)

        lineas_vals = []
        for linea in doc.lineas:
            lineas_vals.append((0, 0, {
                "name": linea.get("descripcion", ""),
                "quantity": float(linea.get("cantidad", 1)),
                "price_unit": float(linea.get("precio", 0)),
            }))

        move = self.env["account.move"].create({
            "move_type": "in_invoice",
            "partner_id": self.partner_id.id,
            "invoice_date": self.fecha_emision.date() if self.fecha_emision else fields.Date.today(),
            "ref": self.consecutivo_emisor,
            "invoice_line_ids": lineas_vals,
            "narration": _("Generada automáticamente desde recepción FE. Clave: %s") % self.clave,
        })

        self.move_id = move
        self.estado = "borrador"
        self.message_post(
            body=_("✅ Factura de proveedor %s creada en borrador.") % move.name
        )

    def action_crear_factura_proveedor(self):
        for rec in self:
            rec._crear_factura_proveedor()

    def action_auto_responder(self):
        for rec in self:
            rec._auto_responder_si_aplica(trigger="manual")

    # ------------------------------------------------------------------
    # Aceptar / Rechazar
    # ------------------------------------------------------------------

    def _plazo_hacienda_esta_vencido(self):
        self.ensure_one()
        fecha_limite = self.fecha_limite_respuesta
        if not fecha_limite:
            return False
        hoy = fields.Date.context_today(self)
        return hoy > fecha_limite

    def _asegurar_plazo_respuesta_hacienda_vigente(self):
        """Impide enviar MensajeReceptor cuando el plazo oficial ya venció."""
        self.ensure_one()
        if not self._plazo_hacienda_esta_vencido():
            return
        fecha_limite = self.fecha_limite_respuesta
        raise UserError(
            _(
                "El plazo para aceptar o rechazar ante Hacienda venció el %(fecha)s. "
                "No se enviará el MensajeReceptor: fuera de plazo no tiene validez tributaria "
                "habitual para ese trámite."
            )
            % {"fecha": fecha_limite}
        )

    def action_aceptar(self):
        """Acepta el comprobante y envía el MensajeReceptor a Hacienda."""
        for rec in self.filtered(lambda r: r.estado in ("nuevo", "borrador")):
            rec._enviar_mensaje_receptor("1", "Comprobante aceptado")

    def action_rechazar(self):
        """Abre wizard para ingresar el motivo de rechazo."""
        self.ensure_one()
        self._asegurar_plazo_respuesta_hacienda_vigente()
        return {
            "type": "ir.actions.act_window",
            "name": _("Motivo de rechazo"),
            "res_model": "fe.reception.reject.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_reception_id": self.id},
        }

    def action_aceptar_parcial(self):
        """Acepta parcialmente con motivo."""
        self.ensure_one()
        self._asegurar_plazo_respuesta_hacienda_vigente()
        return {
            "type": "ir.actions.act_window",
            "name": _("Aceptación parcial"),
            "res_model": "fe.reception.reject.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_reception_id": self.id,
                "default_tipo": "2",
            },
        }

    def _enviar_mensaje_receptor(self, tipo: str, motivo: str):
        """
        Genera y envía el MensajeReceptor a Hacienda.

        Args:
            tipo: "1"=aceptado, "2"=aceptado parcial, "3"=rechazado.
            motivo: Texto del motivo (para Hacienda y el chatter).
        """
        self.ensure_one()
        self._asegurar_plazo_respuesta_hacienda_vigente()
        if not self.xml_comprobante:
            raise UserError(
                _(
                    "Este comprobante fue detectado desde el resumen API de Hacienda, "
                    "pero aún no tiene el XML completo. Adjunte el XML antes de "
                    "aceptarlo, rechazarlo o responderlo a Hacienda."
                )
            )
        company = self.company_id

        # Generar consecutivo de receptor (tipo 05/06/07 según respuesta)
        tipo_consec = {"1": "05", "2": "06", "3": "07"}[tipo]
        from odoo.addons.ae360_fe.cr_fe_services import KeyGenerator
        from odoo import fields as F
        kg = KeyGenerator()
        company._l10n_cr_fe_asegurar_sucursal_caja_default()
        caja = company.l10n_cr_fe_caja_id
        numero_seq = company._l10n_cr_fe_next_sequence(tipo_consec, caja=caja)
        clave_msg, consecutivo_msg = kg.generar(
            cedula_emisor=company.vat,
            tipo_comprobante=tipo_consec,
            numero_secuencial=int(numero_seq),
            fecha=F.Datetime.now(),
            sucursal=int(company.l10n_cr_fe_sucursal or 1),
            terminal=int(company.l10n_cr_fe_terminal or 1),
            tipo_cedula_emisor=company.l10n_cr_fe_cedula_tipo,
        )

        # Generar XML del mensaje receptor
        from decimal import Decimal

        from odoo.addons.ae360_fe.cr_fe_services import XMLBuilder

        fecha_confirmacion_cr = datetime.now(ZoneInfo("America/Costa_Rica")).isoformat()
        builder = XMLBuilder()
        xml_bytes = builder.build_mensaje_receptor(
            clave=self.clave,
            consecutivo_receptor=consecutivo_msg,
            fecha_emision_doc=fecha_confirmacion_cr,
            emisor_cedula=self.emisor_cedula_numero or "",
            receptor_cedula=company.vat or "",
            mensaje=tipo,
            detalle_mensaje=motivo,
            monto_total_impuesto=Decimal(str(self.total_impuesto)),
            total_factura=Decimal(str(self.total_comprobante)),
        )

        # Firmar y enviar
        from odoo.addons.ae360_fe.cr_fe_services import XMLSigner, HaciendaClient

        p12_bytes = company.env["res.company"]._l10n_cr_fe_certificado_p12_bytes(
            company._l10n_cr_fe_certificado_raw_para_crypto(),
        )
        signer = XMLSigner.from_p12_bytes(
            p12_bytes,
            company.l10n_cr_fe_pin_certificado,
        )
        xml_firmado = signer.firmar(xml_bytes)

        if company.l10n_cr_fe_validar_xml_xsd:
            try:
                from lxml.etree import DocumentInvalid, XMLSyntaxError

                from odoo.addons.ae360_fe.cr_fe_services.xsd.xsd_validator import (
                    validar_xml_contra_xsd_por_raiz,
                )

                # El XSD exige nodo ds:Signature (minOccurs=1); se valida el XML ya firmado.
                validar_xml_contra_xsd_por_raiz(xml_firmado, "MensajeReceptor", obligatorio=True)
            except FileNotFoundError as exc:
                raise UserError(
                    _(
                        "Faltan los esquemas XSD en el servidor (archivo: %s). "
                        "Use «Sincronizar XSD v4.4» en el panel FE o el menú Configuración del módulo."
                    )
                    % str(exc)
                ) from exc
            except (DocumentInvalid, XMLSyntaxError) as exc:
                raise UserError(
                    _("El MensajeReceptor firmado no cumple el XSD v4.4:\n%s") % str(exc)
                ) from exc

        xml_b64 = XMLSigner.a_base64(xml_firmado)

        client = HaciendaClient(
            usuario=company.l10n_cr_fe_usuario_atv,
            contrasena=company.l10n_cr_fe_contrasena_atv,
            ambiente=company.l10n_cr_fe_ambiente,
            timeout=company.l10n_cr_fe_timeout,
            cookie_header=company.l10n_cr_fe_waf_cookie,
        )

        resp = client.enviar(
            clave=clave_msg,
            fecha_emision=fecha_confirmacion_cr,
            emisor_cedula_tipo=company.l10n_cr_fe_cedula_tipo,
            emisor_cedula_numero=company.vat,
            receptor_cedula_tipo=self.emisor_cedula_tipo or "02",
            receptor_cedula_numero=self.emisor_cedula_numero or "",
            xml_b64=xml_b64,
        )

        xml_respuesta = b""
        try:
            from odoo.addons.ae360_fe.cr_fe_services.hacienda.hacienda_client import (
                decodificar_respuesta_xml_hacienda_b64,
            )

            respuesta_decodificada = decodificar_respuesta_xml_hacienda_b64(
                getattr(resp, "respuesta_xml_b64", "") or ""
            )
            if respuesta_decodificada:
                xml_respuesta = respuesta_decodificada.encode("utf-8")
        except Exception:
            xml_respuesta = b""

        self.xml_mensaje_receptor = base64.b64encode(xml_firmado)
        self.xml_respuesta_mensaje_receptor = base64.b64encode(xml_respuesta) if xml_respuesta else False
        self.consecutivo_receptor = consecutivo_msg
        self.respuesta_enviada = tipo
        self.mensaje_respuesta = motivo
        self.fecha_respuesta = F.Datetime.now()

        if resp.exitoso:
            mapa_estado = {"1": "aceptado", "2": "aceptado_p", "3": "rechazado"}
            self.estado = "respondido"
            self.message_post(
                body=_("✅ MensajeReceptor enviado a Hacienda. Tipo: %s. Motivo: %s")
                % (mapa_estado.get(tipo, tipo), motivo)
            )
        else:
            self.message_post(
                body=_("⚠️ Error al enviar MensajeReceptor: %s") % resp.mensaje_hacienda
            )

    # ------------------------------------------------------------------
    # Cron: pull automático desde API Hacienda
    # ------------------------------------------------------------------

    @api.model
    def cron_pull_hacienda(self):
        """
        Consulta el resumen oficial de comprobantes en Hacienda para cada compañía.
        Llamado cada 10 minutos por el cron de recepción.
        """
        for company in self.env["res.company"].search([("l10n_cr_fe_habilitado", "=", True)]):
            if not (
                company.vat
                and company.l10n_cr_fe_usuario_atv
                and company.l10n_cr_fe_contrasena_atv
            ):
                _log.info(
                    "Se omite pull de recepción para %s porque faltan VAT o credenciales ATV.",
                    company.name,
                )
                continue
            try:
                self.sudo().with_company(company)._pull_hacienda_company(company)
            except Exception as exc:
                _log.error("Error en pull de recepción para %s: %s", company.name, exc)

    def _pull_hacienda_company(self, company):
        """
        Pull del listado oficial de comprobantes (API recepción) para una compañía.

        Inferencia basada en la documentación oficial:
        el endpoint permite filtrar por `receptor`, pero no devuelve el XML
        firmado del comprobante. Por eso creamos o actualizamos un registro
        "resumen" y esperamos el XML completo por correo o carga manual para
        completar el flujo contable y de aceptación.
        """
        from odoo.addons.ae360_fe.cr_fe_services import HaciendaClient
        client = HaciendaClient(
            usuario=company.l10n_cr_fe_usuario_atv,
            contrasena=company.l10n_cr_fe_contrasena_atv,
            ambiente=company.l10n_cr_fe_ambiente,
            timeout=company.l10n_cr_fe_timeout,
            cookie_header=company.l10n_cr_fe_waf_cookie,
        )
        receptor = f"{company.l10n_cr_fe_cedula_tipo or '02'}{self._digits_only(company.vat).zfill(12)}"
        page_limit = 50
        max_pages = 5
        latest_known = self.search(
            [("company_id", "=", company.id)],
            order="fecha_emision desc, create_date desc",
            limit=1,
        )
        latest_known_date = latest_known.fecha_emision if latest_known else False

        for page in range(max_pages):
            offset = page * page_limit
            listado = client.listar_comprobantes(
                offset=offset,
                limit=page_limit,
                receptor=receptor,
            )
            if not listado.exitoso:
                message = _(
                    "No se pudo consultar el listado de comprobantes en Hacienda para "
                    "%(company)s. %(message)s"
                ) % {
                    "company": company.name,
                    "message": listado.mensaje_hacienda or listado.estado_http,
                }
                raise UserError(
                    message
                )
            if not listado.items:
                break

            nuevos_en_pagina = 0
            conocidos_antiguos = 0
            for item in listado.items:
                detalle = client.obtener_comprobante(item.clave) or item
                before = self.search_count([("clave", "=", item.clave)])
                rec = self.crear_desde_resumen_api(detalle, company=company)
                if before == 0:
                    nuevos_en_pagina += 1
                    rec.message_post(
                        body=_(
                            "Registro creado desde sincronización API de Hacienda. "
                            "Si llega el XML por correo o carga manual, este mismo "
                            "registro se completará automáticamente."
                        )
                    )
                elif latest_known_date and rec.fecha_emision and rec.fecha_emision <= latest_known_date:
                    conocidos_antiguos += 1

            if nuevos_en_pagina == 0 and conocidos_antiguos == len(listado.items):
                break
            if len(listado.items) < page_limit:
                break

    # ------------------------------------------------------------------
    # Cron: alertas de vencimiento próximo
    # ------------------------------------------------------------------

    @api.model
    def cron_alertas_vencimiento(self):
        """
        Crea actividades de alerta para documentos que vencen en 2 días o menos.
        Llamado diariamente.
        """
        hoy = date.today()
        proximos = self.search([
            ("estado", "in", ["nuevo", "borrador"]),
            ("fecha_limite_respuesta", "<=", hoy + timedelta(days=2)),
            ("fecha_limite_respuesta", ">=", hoy),
        ])
        for rec in proximos:
            rec.activity_schedule(
                "mail.mail_activity_data_warning",
                date_deadline=rec.fecha_limite_respuesta,
                note=_(
                    "El comprobante de %s (clave: %s) vence el %s. "
                    "Debe aceptarse o rechazarse a tiempo para mantener el crédito fiscal."
                ) % (rec.emisor_nombre, rec.clave, rec.fecha_limite_respuesta),
            )

    @api.model
    def cron_auto_responder(self):
        pendientes = self.search(
            [
                ("estado", "in", ["nuevo", "borrador"]),
                ("xml_comprobante", "!=", False),
                ("respuesta_enviada", "=", False),
            ]
        )
        for rec in pendientes:
            try:
                rec._auto_responder_si_aplica(trigger="cron")
            except Exception as exc:
                _log.warning("No se pudo aplicar auto-respuesta para %s: %s", rec.clave, exc)
