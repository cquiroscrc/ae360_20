# -*- coding: utf-8 -*-

import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class AE360PrintClientVersion(models.Model):
    """Gestión de versiones del cliente de impresión."""

    _name = "ae360.print.client.version"
    _description = "Versiones del cliente de impresión"
    _order = "version desc"

    name = fields.Char(string="Versión", required=True)
    version = fields.Char(string="Número de versión", required=True)
    release_date = fields.Date(string="Fecha de lanzamiento", default=fields.Date.today)
    state = fields.Selection([
        ("draft", "Borrador"),
        ("published", "Publicado"),
        ("deprecated", "Obsoleto"),
    ], string="Estado", default="draft")

    notes = fields.Text(string="Notas de versión")

    windows_file = fields.Binary(string="Windows (.exe)", attachment=True)
    windows_filename = fields.Char(string="Nombre archivo Windows")
    windows_size = fields.Integer(string="Tamaño (bytes)")

    linux_file = fields.Binary(string="Linux", attachment=True)
    linux_filename = fields.Char(string="Nombre archivo Linux")
    linux_size = fields.Integer(string="Tamaño (bytes)")

    macos_file = fields.Binary(string="macOS", attachment=True)
    macos_filename = fields.Char(string="Nombre archivo macOS")
    macos_size = fields.Integer(string="Tamaño (bytes)")

    download_count = fields.Integer(string="Descargas", default=0)

    company_id = fields.Many2one("res.company", string="Compañía", default=lambda self: self.env.company)

    def action_publish(self):
        """Publica la versión."""
        self.write({"state": "published"})

    def action_deprecate(self):
        """Obsoleta la versión."""
        self.write({"state": "deprecated"})

    def action_download_windows(self):
        """Genera link de descarga para Windows."""
        if not self.windows_file:
            raise UserError(_("No hay archivo Windows disponible."))
        self.download_count += 1
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{self._name}/{self.id}/windows_file/{self.windows_filename}?download=true",
            "target": "new",
        }

    def action_download_linux(self):
        """Genera link de descarga para Linux."""
        if not self.linux_file:
            raise UserError(_("No hay archivo Linux disponible."))
        self.download_count += 1
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{self._name}/{self.id}/linux_file/{self.linux_filename}?download=true",
            "target": "new",
        }

    def action_download_macos(self):
        """Genera link de descarga para macOS."""
        if not self.macos_file:
            raise UserError(_("No hay archivo macOS disponible."))
        self.download_count += 1
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{self._name}/{self.id}/macos_file/{self.macos_filename}?download=true",
            "target": "new",
        }

    @api.model
    def get_latest_version(self):
        """Obtiene la última versión publicada."""
        return self.search([
            ("state", "=", "published"),
            ("company_id", "=", self.env.company.id),
        ], limit=1)

    @api.model
    def action_download_latest_windows(self):
        """Descarga la última versión publicada para Windows."""
        version = self.get_latest_version()
        if not version or not version.windows_file:
            raise UserError(_("No hay versión publicada con archivo Windows disponible."))
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{self._name}/{version.id}/windows_file/{version.windows_filename}?download=true",
            "target": "new",
        }

    @api.model
    def action_download_latest_linux(self):
        """Descarga la última versión publicada para Linux."""
        version = self.get_latest_version()
        if not version or not version.linux_file:
            raise UserError(_("No hay versión publicada con archivo Linux disponible."))
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{self._name}/{version.id}/linux_file/{version.linux_filename}?download=true",
            "target": "new",
        }

    @api.model
    def action_download_latest_macos(self):
        """Descarga la última versión publicada para macOS."""
        version = self.get_latest_version()
        if not version or not version.macos_file:
            raise UserError(_("No hay versión publicada con archivo macOS disponible."))
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{self._name}/{version.id}/macos_file/{version.macos_filename}?download=true",
            "target": "new",
        }

    @api.model
    def _ruta_directorio_proyecto_dotnet(self):
        import os

        return os.path.normpath(
            os.path.join(
                os.path.dirname(os.path.abspath(__file__)),
                "..",
                "..",
                "ae360_print_client_dotnet",
            )
        )

    @api.model
    def _compilar_ejecutable_windows(self):
        """Ejecuta dotnet publish y devuelve el tamaño en bytes del .exe generado."""
        import os
        import subprocess

        client_dir = self._ruta_directorio_proyecto_dotnet()
        dist_dir = os.path.join(client_dir, "dist", "windows")
        exe_path = os.path.join(dist_dir, "AE360PrintClient.exe")

        os.makedirs(dist_dir, exist_ok=True)
        cmd = [
            "dotnet",
            "publish",
            "-c",
            "Release",
            "-r",
            "win-x64",
            "--self-contained",
            "true",
            "/p:PublishSingleFile=true",
            "/p:IncludeNativeLibrariesForSelfExtract=true",
            "-o",
            dist_dir,
        ]
        try:
            result = subprocess.run(
                cmd,
                cwd=client_dir,
                capture_output=True,
                text=True,
                timeout=300,
            )
        except subprocess.TimeoutExpired:
            raise UserError(_("Se agotó el tiempo de compilación (máximo 5 minutos)."))
        if result.returncode != 0:
            err = (result.stderr or result.stdout or "")[:800]
            raise UserError(_("Error al compilar el cliente: %s") % err)
        if not os.path.exists(exe_path):
            raise UserError(_("No se generó el ejecutable en la ruta esperada."))
        return os.path.getsize(exe_path)

    @api.model
    def action_compile_and_upload(self):
        """Genera solo el ejecutable en el servidor (sin registro de versiones)."""
        self._compilar_ejecutable_windows()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Compilación"),
                "message": _(
                    "El ejecutable se generó correctamente. Puede descargarlo desde "
                    '"Compilar / descargar cliente".'
                ),
                "type": "success",
                "sticky": False,
            },
        }
