import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from odoo import _, api, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    ae360_license_server_api_key = fields.Char(
        string="API Key de emision",
        config_parameter="ae360_license_server.api_key",
        copy=False,
    )
    ae360_license_server_private_key = fields.Char(
        string="Llave privada Ed25519",
        config_parameter="ae360_license_server.private_key_pem",
        copy=False,
    )
    ae360_license_server_public_key = fields.Text(
        string="Llave publica Ed25519",
        compute="_compute_public_key",
    )

    @api.depends("ae360_license_server_private_key")
    def _compute_public_key(self):
        for record in self:
            if not record.ae360_license_server_private_key:
                record.ae360_license_server_public_key = False
                continue
            private_key = serialization.load_pem_private_key(
                record.ae360_license_server_private_key.encode(), password=None
            )
            record.ae360_license_server_public_key = private_key.public_key().public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo,
            ).decode()

    def action_generate_license_keys(self):
        self.ensure_one()
        private_key = Ed25519PrivateKey.generate()
        public_pem = private_key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode()
        private_pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode()
        self.env["ir.config_parameter"].sudo().set_param("ae360_license_server.private_key_pem", private_pem)
        self.env["ir.config_parameter"].sudo().set_param("ae360_license_server.public_key_pem", public_pem)
        if not self.ae360_license_server_api_key:
            api_key = base64.urlsafe_b64encode(Ed25519PrivateKey.generate().private_bytes(
                encoding=serialization.Encoding.Raw,
                format=serialization.PrivateFormat.Raw,
                encryption_algorithm=serialization.NoEncryption(),
            )).decode().rstrip("=")
            self.env["ir.config_parameter"].sudo().set_param("ae360_license_server.api_key", api_key)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Llaves generadas"),
                "message": _("Guarde los cambios y copie la llave publica al cliente Odoo."),
                "type": "success",
                "sticky": False,
            },
        }
