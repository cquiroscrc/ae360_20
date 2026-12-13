# -*- coding: utf-8 -*-

import base64
import binascii
import logging
import os
import subprocess
import tempfile
import uuid

from odoo import _, api, fields, models
from odoo.exceptions import UserError


def _to_binary_field_value(content):
    """Normaliza el payload antes de guardarlo en ``fields.Binary``.

    Si ``content`` es una cadena ASCII que ya es Base64 del binario real (p. ej. desde
    un reporte o API), hay que decodificarla una vez. Si se hace solo ``encode('utf-8')``,
    Odoo guarda los *caracteres* Base64 como fichero y la impresión muestra texto ilegible.
    """
    if content is None:
        return False
    if isinstance(content, (bytes, bytearray)):
        raw = bytes(content)
    elif isinstance(content, str):
        texto = (content or "").strip()
        if not texto:
            return False
        raw = None
        try:
            decodificado = base64.b64decode(texto, validate=True)
            if decodificado:
                raw = decodificado
        except (binascii.Error, ValueError):
            pass
        if raw is None:
            raw = texto.encode("utf-8")
    else:
        raw = str(content).encode("utf-8")
    return base64.b64encode(raw)


def _binary_field_to_b64_text(value):
    """Devuelve el contenido del Binary como cadena Base64 para JSON.

    Con ``attachment=True`` (p. ej. ``ae360.print.job.content``), la lectura del
    campo usa ``ir.attachment.datas``, que **ya** es Base64 del binario real
    (bytes ASCII). Una segunda ``b64encode`` duplicaría la capa y el ticket
    mostraría texto Base64 en lugar de ESC/POS o ZPL.
    """
    if not value:
        return ""
    if isinstance(value, memoryview):
        value = value.tobytes()
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("ascii")
    return str(value)


class AE360PrintClient(models.Model):
    """Cliente de impresión con conexión WebSocket."""

    _name = "ae360.print.client"
    _description = "Cliente de impresión AE360"
    _order = "name, create_date desc"

    name = fields.Char(string="Nombre", required=True)
    client_uuid = fields.Char(string="UUID", readonly=True, copy=False)
    access_token = fields.Char(string="Token de acceso", readonly=True, copy=False)
    ws_token = fields.Char(string="Token WebSocket", readonly=True, copy=False)
    company_id = fields.Many2one("res.company", string="Compañía", required=True, default=lambda self: self.env.company)
    user_id = fields.Many2one("res.users", string="Usuario / Estación", help="Usuario de Odoo asociado a esta estación de impresión.")

    state = fields.Selection([
        ("draft", "Borrador"),
        ("registered", "Registrado"),
        ("active", "Activo"),
        ("inactive", "Inactivo"),
        ("disconnected", "Desconectado"),
        ("blocked", "Bloqueado"),
    ], string="Estado", default="draft")

    os_type = fields.Selection([("windows", "Windows"), ("linux", "Linux"), ("macos", "macOS")], string="SO")
    os_version = fields.Char(string="Versión OS")
    hostname = fields.Char(string="Hostname")
    client_version = fields.Char(string="Versión cliente")

    connection_type = fields.Selection([
        ("websocket", "WebSocket (tiempo real)"),
        ("polling", "Polling (alternativo)"),
    ], string="Tipo conexión", default="websocket")

    ws_url = fields.Char(string="URL WebSocket cliente")
    ip_address = fields.Char(string="Última IP")
    last_ping = fields.Datetime(string="Última conexión")
    is_online = fields.Boolean(string="En línea", compute="_compute_is_online", store=False)

    use_fallback = fields.Boolean(string="Habilitar fallback", default=True)
    printer_ids = fields.One2many("ae360.print.client.printer", "client_id", string="Impresoras")
    default_printer_id = fields.Many2one("ae360.print.client.printer", string="Impresora por defecto", domain="[('client_id', '=', id)]")

    total_jobs = fields.Integer(string="Total trabajos", default=0)
    successful_jobs = fields.Integer(string="Exitosos", default=0)
    failed_jobs = fields.Integer(string="Fallidos", default=0)

    job_ids = fields.One2many("ae360.print.job", "client_id", string="Trabajos")

    _sql_constraints = [("unique_client_uuid", "unique(client_uuid)", "El UUID debe ser único.")]

    @api.depends("last_ping")
    def _compute_is_online(self):
        import datetime
        now = fields.Datetime.now()
        for rec in self:
            if not rec.last_ping:
                rec.is_online = False
                continue
            diff = (now - rec.last_ping).total_seconds()
            rec.is_online = diff < 60

    def _generate_tokens(self):
        import secrets
        self.client_uuid = str(uuid.uuid4())
        self.access_token = secrets.token_hex(32)
        self.ws_token = secrets.token_hex(16)

    def _actualizar_printers(self, printers_data):
        # Bloquea la fila del cliente para evitar «could not serialize access due to concurrent update»
        # cuando heartbeat y sincronización de impresoras coinciden (FOR UPDATE serializa en la BD).
        models.Model.lock_for_update(self)
        tipos_validos = {"windows", "cups", "usb", "serial", "network", "unknown"}
        mapa_tipo = {
            "win": "windows",
            "windows": "windows",
            "windowsprint": "windows",
        }

        incoming_names = set()
        for printer_data in printers_data:
            name = (printer_data.get("name") or "").strip()
            if not name:
                continue
            incoming_names.add(name)
            tipo_raw = printer_data.get("type") or "unknown"
            if isinstance(tipo_raw, str):
                tipo_norm = mapa_tipo.get(tipo_raw.lower().strip(), tipo_raw.lower().strip())
            else:
                tipo_norm = "unknown"
            if tipo_norm not in tipos_validos:
                tipo_norm = "unknown"
            existing = self.printer_ids.filtered(lambda p: p.name == name)
            vals = {
                "printer_type": tipo_norm,
                "is_default": bool(printer_data.get("is_default", False)),
            }
            if existing:
                existing.write(vals)
            else:
                self.env["ae360.print.client.printer"].create({
                    "client_id": self.id,
                    "name": name,
                    **vals,
                    "sync_enabled": True,
                })

        stale_printers = self.printer_ids.filtered(lambda p: p.name not in incoming_names)
        if stale_printers:
            self._unlink_auto_synced_impresoras(stale_printers)
            stale_printers.unlink()

        default = self.printer_ids.filtered(lambda p: p.is_default)
        if default:
            self.default_printer_id = default[0].id
        elif self.default_printer_id and self.default_printer_id not in self.printer_ids:
            self.default_printer_id = False

        self._sync_to_ae360_impresoras()

    def _unlink_auto_synced_impresoras(self, client_printers):
        auto_impresoras = self.env["ae360.impresora"].sudo().search([
            ("ae360_auto_sync", "=", True),
            ("impresora_agente_id", "in", client_printers.ids),
        ])
        if auto_impresoras:
            auto_impresoras.unlink()

    def _sync_to_ae360_impresoras(self):
        impresora_model = self.env["ae360.impresora"].sudo()
        synced_printers = self.printer_ids.filtered(lambda p: p.sync_enabled)
        synced_ids = synced_printers.ids

        auto_impresoras = impresora_model.search([
            ("ae360_auto_sync", "=", True),
            ("impresora_agente_id.client_id", "=", self.id),
        ])
        to_unlink = auto_impresoras.filtered(lambda p: (not p.impresora_agente_id) or (p.impresora_agente_id.id not in synced_ids))
        if to_unlink:
            to_unlink.unlink()

        for client_printer in synced_printers:
            domain = [
                ("ae360_auto_sync", "=", True),
                ("impresora_agente_id", "=", client_printer.id),
                ("company_id", "=", self.company_id.id),
                ("user_id", "=", self.user_id.id if self.user_id else False),
            ]
            impresoras = impresora_model.search(domain, order="id asc")
            impresora = impresoras[:1]
            if len(impresoras) > 1:
                (impresoras - impresora).unlink()

            vals = {
                "name": f"{self.name} - {client_printer.name}",
                "company_id": self.company_id.id,
                "user_id": self.user_id.id if self.user_id else False,
                "proposito": (impresora.proposito if impresora else "facturas"),
                "tipo": (impresora.tipo if impresora else "escpos_red"),
                "metodo_conexion": "tcp_raw",
                "impresora_agente_id": client_printer.id,
                "activa": True,
                "ae360_auto_sync": True,
            }
            if impresora:
                impresora.write(vals)
            else:
                impresora_model.create(vals)

    def _get_synced_printers(self):
        """Devuelve solo las impresoras con sincronización activada."""
        return self.printer_ids.filtered(lambda p: p.sync_enabled)

    def action_activate(self):
        self.write({"state": "active"})

    def action_deactivate(self):
        self.write({"state": "inactive"})

    def action_compile_and_upload(self):
        """Genera el ejecutable en el servidor (sin registro de versiones)."""
        return self.env["ae360.print.client.version"].action_compile_and_upload()

    def action_send_job(self, printer_name, content, content_type="raw", title="", **kwargs):
        """Envía un trabajo de impresión al cliente en tiempo real."""
        titulo = title or _("Impresión")
        job = self.env["ae360.print.job"].create({
            "name": titulo,
            "client_id": self.id,
            "printer_name": printer_name,
            "content": _to_binary_field_value(content),
            "content_type": content_type,
            "title": titulo,
            "state": "pending",
            **kwargs,
        })
        self._notificar_trabajo(job)
        return job

    def _notificar_trabajo(self, job):
        """Notifica al cliente vía WebSocket."""
        try:
            import requests
            if self.ws_url:
                requests.post(
                    f"{self.ws_url}/print",
                    json={
                        "job_uuid": job.job_uuid,
                        "title": job.title,
                        "printer_name": job.printer_name,
                        "content_type": job.content_type,
                        "content": _binary_field_to_b64_text(job.content),
                    },
                    headers={"X-WS-Token": self.ws_token},
                    timeout=10,
                )
                job.action_send()
        except Exception as e:
            job.write({"state": "failed", "error_message": str(e)})

    def action_send_job_async(self, printer_name, content, content_type="raw", title="", **kwargs):
        """Envía trabajo sin esperar respuesta inmediata (para WebSocket real)."""
        from ..services.print_job_service import PrintJobService
        service = self.env["ae360.print.job.service"].sudo()
        service.create_and_send(self.id, printer_name, content, content_type, title, **kwargs)


class AE360PrintClientPrinter(models.Model):
    _name = "ae360.print.client.printer"
    _description = "Impresora del cliente"

    client_id = fields.Many2one("ae360.print.client", string="Cliente", required=True, ondelete="cascade")
    user_id = fields.Many2one("res.users", string="Usuario / Estación", related="client_id.user_id", store=True, readonly=True)
    name = fields.Char(string="Nombre", required=True)
    printer_type = fields.Selection([
        ("windows", "Windows Print"),
        ("cups", "CUPS"),
        ("usb", "USB"),
        ("serial", "Serial"),
        ("network", "Red"),
        ("unknown", "Desconocido"),
    ], string="Tipo")
    is_default = fields.Boolean(string="Por defecto")
    order = fields.Integer(string="Orden fallback", default=0)
    driver = fields.Char(string="Driver")
    state = fields.Selection([
        ("available", "Disponible"),
        ("busy", "Ocupada"),
        ("error", "Error"),
        ("offline", "Desconectada"),
    ], string="Estado", default="available")
    jobs_printed = fields.Integer(string="Trabajos", default=0)
    sync_enabled = fields.Boolean(string="Sincronizar con Odoo", default=True, help="Si está desmarcada, la impresora no se mostrará en el servidor ni recibirá trabajos.")


class AE360PrintJob(models.Model):
    _name = "ae360.print.job"
    _description = "Trabajo de impresión"

    name = fields.Char(string="Nombre", required=True)
    job_uuid = fields.Char(string="UUID", readonly=True, copy=False)
    client_id = fields.Many2one("ae360.print.client", string="Cliente", required=True, ondelete="cascade")
    printer_name = fields.Char(string="Impresora destino")
    printer_id = fields.Many2one("ae360.print.client.printer", string="Impresora", domain="[('client_id', '=', client_id)]")
    content_type = fields.Selection([("raw", "Raw"), ("zpl", "ZPL"), ("pdf", "PDF"), ("text", "Texto")], default="raw")
    content = fields.Binary(string="Contenido", attachment=True)
    content_filename = fields.Char(string="Archivo")
    content_size = fields.Integer(string="Tamaño")
    title = fields.Char(string="Título")
    copies = fields.Integer(string="Copias", default=1)
    state = fields.Selection([
        ("draft", "Borrador"),
        ("pending", "Pendiente"),
        ("sent", "Enviado"),
        ("printing", "Imprimiendo"),
        ("completed", "Completado"),
        ("failed", "Fallido"),
        ("cancelled", "Cancelado"),
    ], default="draft")

    fallback_attempts = fields.Integer(string="Intentos fallback", default=0)
    max_fallback_attempts = fields.Integer(string="Máx. intentos", default=3)
    original_printer = fields.Char(string="Impresora original")
    error_message = fields.Text(string="Error")

    res_model = fields.Char(string="Modelo")
    res_id = fields.Integer(string="ID")
    print_reason = fields.Char(string="Razón")

    create_date = fields.Datetime(string="Creado", readonly=True)
    sent_date = fields.Datetime(string="Enviado")
    complete_date = fields.Datetime(string="Completado")

    _sql_constraints = [("unique_job_uuid", "unique(job_uuid)", "El UUID debe ser único.")]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("job_uuid"):
                vals["job_uuid"] = str(uuid.uuid4())
        return super().create(vals_list)

    def action_send(self):
        self.write({"state": "sent", "sent_date": fields.Datetime.now()})

    def action_complete(self, bytes_printed=0):
        self.write({"state": "completed", "complete_date": fields.Datetime.now()})
        if self.client_id:
            # Incremento atómico: evita carreras con heartbeat / sync en la misma fila cliente.
            ahora = fields.Datetime.now()
            self.env.cr.execute(
                """
                UPDATE ae360_print_client
                SET successful_jobs = COALESCE(successful_jobs, 0) + 1,
                    write_date = %s,
                    write_uid = %s
                WHERE id = %s
                """,
                [ahora, self.env.uid, self.client_id.id],
            )
            self.client_id.invalidate_recordset(["successful_jobs", "write_date", "write_uid"])

    def action_fail(self, error_message, try_fallback=True):
        self.write({"state": "failed", "error_message": error_message})
        if self.client_id:
            ahora = fields.Datetime.now()
            self.env.cr.execute(
                """
                UPDATE ae360_print_client
                SET failed_jobs = COALESCE(failed_jobs, 0) + 1,
                    total_jobs = COALESCE(total_jobs, 0) + 1,
                    write_date = %s,
                    write_uid = %s
                WHERE id = %s
                """,
                [ahora, self.env.uid, self.client_id.id],
            )
            self.client_id.invalidate_recordset(
                ["failed_jobs", "total_jobs", "write_date", "write_uid"],
            )
        if try_fallback and self.client_id.use_fallback and self.fallback_attempts < self.max_fallback_attempts:
            self._try_fallback()

    def _try_fallback(self):
        self.fallback_attempts += 1
        printers = self.client_id.printer_ids.filtered(lambda p: p.sync_enabled).sorted("order")
        current = self.printer_name
        for p in printers:
            if p.name != current:
                self.write({
                    "printer_name": p.name,
                    "printer_id": p.id,
                })
                self.client_id._notificar_trabajo(self)
                break


class AE360PrintJobService(models.Model):
    _name = "ae360.print.job.service"
    _description = "Servicio de trabajos de impresión"

    def create_and_send(self, client_id, printer_name, content, content_type, title, **kwargs):
        """Crea y envía un trabajo al cliente vía WebSocket."""
        client = self.env["ae360.print.client"].browse(client_id)

        if not client.is_online:
            raise UserError(_("El cliente está desconectado. Espere a que se conecte o configure fallback."))

        titulo = title or _("Impresión")
        job = self.env["ae360.print.job"].create({
            "name": titulo,
            "client_id": client.id,
            "printer_name": printer_name,
            "content": _to_binary_field_value(content),
            "content_type": content_type,
            "title": titulo,
            "state": "pending",
            **kwargs,
        })

        self._send_via_websocket(client, job)
        return job

    def _send_via_websocket(self, client, job):
        """Envía el trabajo vía WebSocket al cliente."""
        try:
            import base64
            import requests

            if not client.ws_url:
                raise UserError(_("El cliente no tiene URL WebSocket configurada."))

            content_encoded = _binary_field_to_b64_text(job.content)

            response = requests.post(
                f"{client.ws_url}/print",
                json={
                    "job_uuid": job.job_uuid,
                    "job_id": job.id,
                    "title": job.title,
                    "printer_name": job.printer_name,
                    "content_type": job.content_type,
                    "content": content_encoded,
                    "content_size": job.content_size,
                    "copies": job.copies,
                    "print_reason": job.print_reason,
                },
                headers={
                    "X-WS-Token": client.ws_token,
                    "Content-Type": "application/json",
                },
                timeout=15,
            )

            if response.status_code == 200:
                job.action_send()
                return True
            else:
                job.write({"state": "failed", "error_message": f"HTTP {response.status_code}: {response.text}"})
                return False

        except requests.exceptions.ConnectionError:
            job.write({"state": "failed", "error_message": "Cliente no conectado"})
            models.Model.lock_for_update(client)
            client.write({"state": "disconnected"})
            return False
        except Exception as e:
            job.write({"state": "failed", "error_message": str(e)})
            return False
