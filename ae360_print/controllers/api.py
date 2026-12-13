# -*- coding: utf-8 -*-

import base64
import json
import uuid
import logging

from odoo import fields, http, models
from odoo.http import request, Response

from ..models.ae360_print_client import _binary_field_to_b64_text
from werkzeug.exceptions import Unauthorized

_logger = logging.getLogger(__name__)


class AE360PrintClientController(http.Controller):
    """API para clientes de impresión (Arquitectura Cliente -> Odoo con WebSocket)."""

    def _get_client_from_auth(self, path_uuid=None):
        """Obtiene el cliente validando el token."""
        client_uuid = (
            request.httprequest.headers.get("X-Client-UUID")
            or request.params.get("client_uuid")
            or path_uuid
        )
        access_token = (
            request.httprequest.headers.get("X-Access-Token")
            or request.params.get("access_token")
        )

        if not client_uuid or not access_token:
            return None

        client = request.env["ae360.print.client"].sudo().search([
            ("client_uuid", "=", client_uuid),
            ("access_token", "=", access_token),
        ], limit=1)

        return client

    def _cliente_con_bloqueo_escritura(self, client):
        """Bloquea la fila en BD hasta fin de transacción (evita carreras con sync de impresoras)."""
        cliente = client.sudo()
        models.Model.lock_for_update(cliente)
        return cliente

    def _resolve_user_id(self, data):
        """Resuelve el user_id desde los datos de registro.

        Acepta: user_id (int), login (str), o devuelve False si no se proporciona.
        """
        user_id = data.get("user_id")
        if user_id:
            return int(user_id)
        login = data.get("login")
        if login:
            user = request.env["res.users"].sudo().search([("login", "=", login)], limit=1)
            if user:
                return user.id
        return False

    def _log_connection(self, client, event_type, message, state="info", request_data=None, response_data=None):
        """Registra un evento de conexión."""
        try:
            client_id = client.id if client else False
            request.env["ae360.print.log"].sudo().log_event(
                client_id=client_id,
                event_type=event_type,
                message=message,
                state=state,
                ip_address=request.httprequest.remote_addr,
                request_data=request_data,
                response_data=response_data,
            )
        except Exception:
            pass

    def _json_response(self, data, status=200):
        return Response(
            json.dumps(data, default=str),
            status=status,
            mimetype="application/json",
        )

    # Handler JSON-RPC removido intencionalmente - el cliente .NET usa HTTP plano

    @http.route("/api/ae360_print/client/register", methods=["POST"], type="http", auth="public", csrf=False, cors="*")
    def register_client_http(self, **kwargs):
        """Registra un nuevo cliente (HTTP POST plano, compatible con .NET client)."""
        try:
            try:
                data = json.loads(request.httprequest.data)
            except (json.JSONDecodeError, ValueError):
                return self._json_response({"success": False, "error": "Invalid JSON body"}, 400)

            if not data.get("name"):
                return self._json_response({"success": False, "error": "El nombre es requerido"}, 400)

            # Usar compañía del usuario si se proporciona login, sino la actual
            company_id = request.env.company.id
            user_id = self._resolve_user_id(data)
            if user_id:
                user = request.env["res.users"].sudo().browse(user_id)
                if user and user.company_id:
                    company_id = user.company_id.id

            client_model = request.env["ae360.print.client"].sudo()
            hostname = (data.get("hostname") or "").strip()
            client_name = (data.get("name") or "").strip()

            domain = [
                ("name", "=", client_name),
                ("company_id", "=", company_id),
            ]
            if hostname:
                domain.append(("hostname", "=", hostname))
            if user_id:
                domain.append(("user_id", "=", user_id))
            else:
                domain.append(("user_id", "=", False))

            client = client_model.search(domain, limit=1)
            vals = {
                "name": client_name,
                "os_type": data.get("os_type", ""),
                "os_version": data.get("os_version", ""),
                "hostname": hostname,
                "client_version": data.get("client_version", "2.0.0"),
                "connection_type": data.get("connection_type", "polling"),
                "company_id": company_id,
                "user_id": user_id,
                "state": "registered",
            }

            if client:
                client = self._cliente_con_bloqueo_escritura(client)
                client.write(vals)
            else:
                client = client_model.create(vals)

            client = self._cliente_con_bloqueo_escritura(client)
            client._generate_tokens()

            printers_data = data.get("printers", [])
            _logger.info(f"Registro: cliente={data.get('name')}, impresoras recibidas={len(printers_data)}: {printers_data}")
            if printers_data:
                client.sudo()._actualizar_printers(printers_data)

            printers = [{"name": p.name, "type": p.printer_type, "is_default": p.is_default, "state": p.state} for p in client.printer_ids]
            _logger.info(f"Impresoras en BD tras registro: {printers}")

            self._log_connection(
                client, "register",
                f"Cliente registrado: {client.name} ({client.hostname})",
                state="success",
                request_data=data,
                response_data={"client_uuid": client.client_uuid},
            )

            return self._json_response({
                "success": True,
                "client_uuid": client.client_uuid,
                "access_token": client.access_token,
                "refresh_token": client.ws_token,
                "client_id": client.id,
                "printers": printers,
            }, 201)
        except Exception as e:
            return self._json_response({"success": False, "error": str(e)}, 500)

    @http.route("/api/ae360_print/client/<string:client_uuid>/heartbeat", methods=["POST"], type="jsonrpc", auth="public", csrf=False, cors="*")
    def heartbeat(self, client_uuid, **post):
        """Heartbeat del cliente (JSON-RPC)."""
        client = self._get_client_from_auth(path_uuid=client_uuid)
        if not client:
            self._log_connection(None, "error", f"Heartbeat fallido: cliente {client_uuid} no encontrado", state="error")
            raise Unauthorized("Cliente no encontrado o token inválido")

        ip_address = request.httprequest.remote_addr
        was_online = client.is_online
        cliente = self._cliente_con_bloqueo_escritura(client)
        cliente.write({
            "last_ping": fields.Datetime.now(),
            "ip_address": ip_address,
            "state": "active",
        })

        if not was_online:
            self._log_connection(
                cliente, "reconnect",
                f"Cliente reconectado: {cliente.name} ({ip_address})",
                state="success",
            )

        return {"success": True, "timestamp": fields.Datetime.now().isoformat()}

    @http.route("/api/ae360_print/client/<string:client_uuid>/heartbeat", methods=["POST"], type="http", auth="public", csrf=False, cors="*")
    def heartbeat_http(self, client_uuid, **kwargs):
        """Heartbeat del cliente (HTTP POST plano, compatible con .NET client)."""
        client = self._get_client_from_auth(path_uuid=client_uuid)
        if not client:
            self._log_connection(None, "error", f"Heartbeat fallido: cliente {client_uuid} no encontrado", state="error")
            return self._json_response({"success": False, "error": "Cliente no encontrado o token inválido"}, 401)

        ip_address = request.httprequest.remote_addr
        was_online = client.is_online
        cliente = self._cliente_con_bloqueo_escritura(client)
        cliente.write({
            "last_ping": fields.Datetime.now(),
            "ip_address": ip_address,
            "state": "active",
        })

        if not was_online:
            self._log_connection(
                cliente, "reconnect",
                f"Cliente reconectado: {cliente.name} ({ip_address})",
                state="success",
            )

        return self._json_response({"success": True, "timestamp": fields.Datetime.now().isoformat()})

    def _sync_printers_payload(self, client_uuid):
        client = self._get_client_from_auth(path_uuid=client_uuid)
        if not client:
            return None, None, self._json_response({"success": False, "error": "Cliente no encontrado"}, 401)
        try:
            data = json.loads(request.httprequest.data or b"{}")
        except (json.JSONDecodeError, ValueError):
            return None, None, self._json_response({"success": False, "error": "JSON inválido"}, 400)
        printers_data = data.get("printers", [])
        return client, printers_data, None

    @http.route("/api/ae360_print/client/<string:client_uuid>/printers", methods=["POST"], type="http", auth="public", csrf=False, cors="*")
    def update_printers(self, client_uuid, **kwargs):
        """Actualiza la lista de impresoras (HTTP JSON plano)."""
        client, printers_data, error_response = self._sync_printers_payload(client_uuid)
        if error_response:
            return error_response
        client.sudo()._actualizar_printers(printers_data)

        self._log_connection(
            client, "printer_update",
            f"Actualización de impresoras: {len(printers_data)} impresoras",
            state="success",
            request_data={"printers_count": len(printers_data)},
        )

        return self._json_response({"success": True, "printers_count": len(printers_data)})

    @http.route(
        "/api/ae360_print/client/<string:client_uuid>/sync_printers",
        methods=["POST"],
        type="http",
        auth="public",
        csrf=False,
        cors="*",
    )
    def sync_printers_http(self, client_uuid, **kwargs):
        """Alias compatible para sincronizar impresoras (HTTP JSON plano)."""
        return self.update_printers(client_uuid, **kwargs)

    @http.route("/api/ae360_print/client/<string:client_uuid>/jobs", methods=["GET"], type="http", auth="public", csrf=False, cors="*")
    def get_jobs(self, client_uuid, **kwargs):
        """Obtiene trabajos pendientes (para fallback polling)."""
        client = self._get_client_from_auth(path_uuid=client_uuid)
        if not client:
            return self._json_response({"success": False, "error": "Cliente no encontrado"}, 401)

        jobs = request.env["ae360.print.job"].sudo().search([
            ("client_id", "=", client.id),
            ("state", "=", "pending"),
        ], limit=10)

        jobs_data = []
        for job in jobs:
            job.action_send()
            content_b64 = _binary_field_to_b64_text(job.content)
            jobs_data.append({
                "job_id": job.id,
                "job_uuid": job.job_uuid,
                "title": job.title,
                "printer_name": job.printer_name,
                "content_type": job.content_type,
                "content": content_b64,
                "content_size": job.content_size,
            })

        return self._json_response({"success": True, "jobs": jobs_data})

    @http.route("/api/ae360_print/client/<string:client_uuid>/jobs/<string:job_uuid>/status", methods=["POST"], type="jsonrpc", auth="public", csrf=False, cors="*")
    def update_job_status(self, client_uuid, job_uuid, **post):
        """Actualiza el estado de un trabajo (JSON-RPC)."""
        client = self._get_client_from_auth(path_uuid=client_uuid)
        if not client:
            return {"success": False, "error": "Cliente no encontrado"}

        job = request.env["ae360.print.job"].search([
            ("job_uuid", "=", job_uuid),
            ("client_id", "=", client.id),
        ], limit=1)

        if not job:
            return {"success": False, "error": "Trabajo no encontrado"}

        data = request.jsonrequest
        status = data.get("status")

        if status == "completed":
            job.action_complete(data.get("bytes_printed", 0))
            if job.printer_id:
                job.printer_id.jobs_printed += 1
            self._log_connection(
                client, "job_status",
                f"Trabajo completado: {job.title}",
                state="success",
                response_data={"bytes_printed": data.get("bytes_printed", 0)},
            )

        elif status == "failed":
            try_fallback = data.get("try_fallback", True)
            job.action_fail(data.get("error_message", "Error"), try_fallback)
            self._log_connection(
                client, "job_status",
                f"Trabajo fallido: {job.title} - {data.get('error_message', 'Error')}",
                state="error",
            )

        return {"success": True}

    @http.route(
        [
            "/api/ae360_print/client/<string:client_uuid>/jobs/<string:job_uuid>/status",
            "/api/ae360_print/client/<string:client_uuid>/job/<string:job_uuid>/status",
        ],
        methods=["POST"], type="http", auth="public", csrf=False, cors="*")
    def update_job_status_http(self, client_uuid, job_uuid, **kwargs):
        """Actualiza el estado de un trabajo (HTTP POST plano, compatible con .NET client)."""
        client = self._get_client_from_auth(path_uuid=client_uuid)
        if not client:
            return self._json_response({"success": False, "error": "Cliente no encontrado"}, 401)

        job = request.env["ae360.print.job"].sudo().search([
            ("job_uuid", "=", job_uuid),
            ("client_id", "=", client.id),
        ], limit=1)

        if not job:
            return self._json_response({"success": False, "error": "Trabajo no encontrado"}, 404)

        try:
            data = json.loads(request.httprequest.data) if request.httprequest.data else {}
        except (json.JSONDecodeError, ValueError):
            data = {}

        new_state = data.get("state") or data.get("status")

        if new_state in ("completed", "done"):
            job.action_complete(data.get("bytes_printed", 0))
            if job.printer_id:
                job.printer_id.jobs_printed += 1
            self._log_connection(
                client, "job_status",
                f"Trabajo completado: {job.title}",
                state="success",
            )
        elif new_state in ("failed",):
            try_fallback = data.get("try_fallback", True)
            job.action_fail(data.get("error_message") or data.get("error") or "Error", try_fallback)
            self._log_connection(
                client, "job_status",
                f"Trabajo fallido: {job.title}",
                state="error",
            )

        return self._json_response({"success": True})

    @http.route("/api/ae360_print/client/<string:client_uuid>/info", methods=["GET"], type="http", auth="public", csrf=False, cors="*")
    def get_client_info(self, client_uuid, **kwargs):
        """Obtiene información del cliente."""
        client = self._get_client_from_auth(path_uuid=client_uuid)
        if not client:
            return self._json_response({"success": False, "error": "Cliente no encontrado"}, 401)

        printers = [{"name": p.name, "type": p.printer_type, "is_default": p.is_default, "state": p.state} for p in client.printer_ids]

        return self._json_response({
            "success": True,
            "client": {
                "id": client.id,
                "name": client.name,
                "state": client.state,
                "is_online": client.is_online,
                "printers": printers,
            }
        })


class AE360PrintWebSocket(http.Controller):
    """WebSocket para comunicación en tiempo real."""

    @http.route("/ws/ae360_print", websocket=True, auth="public", cors="*")
    def websocket_print(self):
        from odoo.addons.websocket.controllers.websocket import WebSocketController
        return WebSocketController().websocket()


class AE360PrintClientDownload(http.Controller):
    """Descarga y compilación del cliente .NET."""
    @http.route("/ae360_print/client/pagina_compilacion", type="http", auth="user")
    def pagina_compilacion(self):
        """Redirige a la descarga del cliente Windows."""
        return request.redirect("/ae360_print/client/download/windows")


    def _json_response(self, data, status=200):
        return Response(
            json.dumps(data, default=str),
            status=status,
            mimetype="application/json",
        )

    @http.route("/ae360_print/client/download/windows", type="http", auth="user", cors="*")
    def download_windows_client(self):
        """Compila y ofrece el ejecutable para Windows."""
        import os
        import subprocess
        
        client_dir = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            '..', '..', 'ae360_print_client_dotnet'
        )
        client_dir = os.path.normpath(client_dir)
        dist_dir = os.path.join(client_dir, 'dist', 'windows')
        exe_path = os.path.join(dist_dir, 'AE360PrintClient.exe')
        
        # Compilar si no existe o se solicita recompilación
        rebuild = request.params.get('rebuild', '').lower() in ('1', 'true', 'yes')
        if rebuild or not os.path.exists(exe_path):
            try:
                os.makedirs(dist_dir, exist_ok=True)
                
                cmd = [
                    'dotnet', 'publish', '-c', 'Release', '-r', 'win-x64',
                    '--self-contained', 'true',
                    '/p:PublishSingleFile=true',
                    '/p:IncludeNativeLibrariesForSelfExtract=true',
                    '-o', dist_dir
                ]
                result = subprocess.run(
                    cmd, cwd=client_dir, capture_output=True, text=True,
                    timeout=300
                )
                
                if result.returncode != 0:
                    return self._json_response({
                        'success': False,
                        'error': f'Error de compilación: {result.stderr[:500]}'
                    }, 500)
                    
                if not os.path.exists(exe_path):
                    return self._json_response({
                        'success': False,
                        'error': 'Ejecutable no generado'
                    }, 500)
                    
            except subprocess.TimeoutExpired:
                return self._json_response({
                    'success': False,
                    'error': 'Timeout en compilación (5 min)'
                }, 500)
            except Exception as e:
                return self._json_response({
                    'success': False,
                    'error': str(e)
                }, 500)
        
        # Devolver archivo
        if not os.path.exists(exe_path):
            return self._json_response({
                'success': False,
                'error': 'Ejecutable no encontrado'
            }, 404)
            
        return http.send_file(
            request.env, exe_path,
            as_attachment=True,
            download_name='AE360PrintClient.exe'
        )

    @http.route("/ae360_print/client/compile", type="jsonrpc", auth="user", cors="*")
    def compile_client(self):
        """Compila el cliente en disco (sin crear registros de versión)."""
        from odoo.exceptions import UserError

        try:
            tamano = request.env["ae360.print.client.version"]._compilar_ejecutable_windows()
            return {
                "success": True,
                "message": "Compilado correctamente",
                "size": tamano,
                "download_url": "/ae360_print/client/download/windows",
            }
        except UserError as exc:
            return {"success": False, "error": exc.args[0]}
        except Exception as exc:
            return {"success": False, "error": str(exc)}