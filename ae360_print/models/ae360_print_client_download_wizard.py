# -*- coding: utf-8 -*-

import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class AE360PrintClientDownloadWizard(models.TransientModel):
    _name = "ae360.print.client.download.wizard"
    _description = "Wizard de descarga del cliente"

    version_id = fields.Many2one("ae360.print.client.version", string="Versión")
    version_name = fields.Char(string="Versión", related="version_id.version")
    release_date = fields.Date(string="Fecha", related="version_id.release_date")
    download_count = fields.Integer(string="Descargas", related="version_id.download_count")
    notes = fields.Text(string="Notas", related="version_id.notes")
    has_windows = fields.Boolean(string="Windows disponible", compute="_compute_files")
    has_linux = fields.Boolean(string="Linux disponible", compute="_compute_files")
    has_macos = fields.Boolean(string="macOS disponible", compute="_compute_files")

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        version = self.env["ae360.print.client.version"].get_latest_version()
        if version:
            res["version_id"] = version.id
        return res

    @api.depends("version_id")
    def _compute_files(self):
        for rec in self:
            if rec.version_id:
                rec.has_windows = bool(rec.version_id.windows_file)
                rec.has_linux = bool(rec.version_id.linux_file)
                rec.has_macos = bool(rec.version_id.macos_file)
            else:
                rec.has_windows = False
                rec.has_linux = False
                rec.has_macos = False

    def action_download_windows(self):
        if not self.version_id or not self.version_id.windows_file:
            raise UserError(_("No hay archivo Windows disponible."))
        self.version_id.download_count += 1
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/ae360.print.client.version/{self.version_id.id}/windows_file/{self.version_id.windows_filename}?download=true",
            "target": "new",
        }

    def action_download_linux(self):
        if not self.version_id or not self.version_id.linux_file:
            raise UserError(_("No hay archivo Linux disponible."))
        self.version_id.download_count += 1
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/ae360.print.client.version/{self.version_id.id}/linux_file/{self.version_id.linux_filename}?download=true",
            "target": "new",
        }

    def action_download_macos(self):
        if not self.version_id or not self.version_id.macos_file:
            raise UserError(_("No hay archivo macOS disponible."))
        self.version_id.download_count += 1
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/ae360.print.client.version/{self.version_id.id}/macos_file/{self.version_id.macos_filename}?download=true",
            "target": "new",
        }
