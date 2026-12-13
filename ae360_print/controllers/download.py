# -*- coding: utf-8 -*-
import base64
import binascii
import logging

from odoo import http
from odoo.http import request, Response

_logger = logging.getLogger(__name__)


class AE360DownloadController(http.Controller):
    """Descarga directa del cliente de impresión."""

    @http.route(
        "/ae360_print/client/pagina_compilacion",
        type="http",
        auth="user",
        methods=["GET"],
    )
    def pagina_compilacion_cliente(self):
        """Página con botones Compilar / Descargar (cliente .NET Windows)."""
        return request.render("ae360_print.ae360_print_client_download_template")

    @http.route("/ae360_print/download", type="http", auth="public", csrf=False)
    def download_client(self, platform="windows", **kwargs):
        """Descarga la última versión publicada del cliente."""
        platform = platform or "windows"
        version = request.env["ae360.print.client.version"].sudo().search([
            ("state", "=", "published"),
        ], order="version desc", limit=1)

        if not version:
            return Response("No hay versión publicada disponible.", status=404)

        file_field = f"{platform}_file"
        filename_field = f"{platform}_filename"

        file_data = getattr(version, file_field, None)
        filename = getattr(version, filename_field, f"AE360PrintClient_{platform}.exe")

        if not file_data:
            return Response(f"No hay archivo para {platform} en esta versión.", status=404)

        version.download_count += 1

        try:
            if isinstance(file_data, str):
                content = base64.b64decode(file_data, validate=True)
            elif isinstance(file_data, (bytes, bytearray)):
                content = base64.b64decode(file_data, validate=True)
            else:
                content = base64.b64decode(bytes(file_data), validate=True)
        except (binascii.Error, ValueError, TypeError):
            content = file_data if isinstance(file_data, (bytes, bytearray)) else str(file_data).encode("latin1", errors="ignore")
            _logger.warning("Archivo de versión no estaba en base64 válido; se entrega como binario crudo")

        headers = [
            ("Content-Type", "application/octet-stream"),
            ("Content-Disposition", f'attachment; filename="{filename}"'),
            ("Content-Length", str(len(content))),
        ]

        return Response(content, headers=headers)
