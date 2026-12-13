# -*- coding: utf-8 -*-
import base64
import json

from cryptography.hazmat.primitives import serialization

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class AE360LicenseContract(models.Model):
    _name = "ae360.license.contract"
    _description = "Contrato de licencia AE360"
    _order = "contract_ref"

    name = fields.Char(compute="_compute_name", store=True)
    contract_ref = fields.Char(string="Contrato AE360", required=True, index=True)
    customer_name = fields.Char(string="Cliente", required=True)
    customer_email = fields.Char(string="Correo de contacto")
    status = fields.Selection(
        selection=[
            ("draft", "Borrador"),
            ("active", "Activo"),
            ("suspended", "Suspendido"),
            ("expired", "Expirado"),
        ],
        default="draft",
        required=True,
    )
    product_license_type = fields.Selection(
        selection=[
            ("perpetual", "Perpetua"),
            ("subscription", "Suscripcion"),
        ],
        string="Tipo de licencia",
        default="perpetual",
        required=True,
    )
    maintenance_active = fields.Boolean(string="Mantenimiento activo", default=False)
    maintenance_until = fields.Date(string="Mantenimiento hasta")
    support_plan = fields.Char(string="Plan de soporte")
    bound_database_uuid = fields.Char(string="UUID permitido")
    bound_base_url = fields.Char(string="URL permitida")
    company_vat = fields.Char(string="Identificacion fiscal esperada")
    notes = fields.Text(string="Notas")
    last_request_at = fields.Datetime(string="Ultima solicitud", readonly=True)
    last_issued_at = fields.Datetime(string="Ultima emision", readonly=True)
    feature_ids = fields.One2many("ae360.license.contract.feature", "contract_id", string="Funciones")

    _sql_constraints = [
        ("contract_ref_unique", "unique(contract_ref)", "El contrato AE360 debe ser unico."),
    ]

    @api.depends("contract_ref", "customer_name")
    def _compute_name(self):
        for record in self:
            record.name = "%s - %s" % (record.contract_ref or "", record.customer_name or "")

    def _private_key(self):
        private_key_pem = self.env["ir.config_parameter"].sudo().get_param("ae360_license_server.private_key_pem")
        if not private_key_pem:
            raise UserError(_("Configure la llave privada del servidor de licencias en Ajustes."))
        return serialization.load_pem_private_key(private_key_pem.encode(), password=None)

    def _sign_payload(self, payload):
        private_key = self._private_key()
        payload_bytes = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        return base64.b64encode(private_key.sign(payload_bytes)).decode()

    def _features_payload(self, requested_features):
        self.ensure_one()
        if self.feature_ids:
            features = self.feature_ids.filtered("enabled")
        else:
            features = self.env["ae360.license.contract.feature"]
        if features:
            return [
                {
                    "code": feature.code,
                    "name": feature.name,
                    "enabled": feature.enabled,
                    "valid_until": feature.valid_until.isoformat() if feature.valid_until else False,
                }
                for feature in features
            ]
        return [
            {
                "code": code,
                "name": code,
                "enabled": True,
                "valid_until": False,
            }
            for code in requested_features
        ]

    def issue_signed_license(self, request_payload):
        self.ensure_one()

        request_db_uuid = (request_payload.get("database_uuid") or "").strip()
        request_base_url = (request_payload.get("base_url") or "").rstrip("/")
        request_vat = (request_payload.get("company_vat") or "").strip()
        requested_features = request_payload.get("requested_features") or []

        if self.bound_database_uuid and self.bound_database_uuid != request_db_uuid:
            raise UserError(_("La licencia ya esta vinculada a otra base de datos."))
        if self.bound_base_url and self.bound_base_url.rstrip("/") != request_base_url:
            raise UserError(_("La licencia ya esta vinculada a otra URL."))
        if self.company_vat and request_vat and self.company_vat != request_vat:
            raise UserError(_("La identificacion fiscal no coincide con el contrato configurado."))

        if not self.bound_database_uuid:
            self.bound_database_uuid = request_db_uuid
        if not self.bound_base_url:
            self.bound_base_url = request_base_url

        product_status = "suspended" if self.status in {"suspended", "expired"} else "active"
        payload = {
            "issuer": "AE360",
            "product_status": product_status,
            "product_license_type": self.product_license_type or "perpetual",
            "contract_ref": self.contract_ref,
            "customer_name": self.customer_name,
            "database_uuid": self.bound_database_uuid,
            "base_url": self.bound_base_url,
            "company_name": request_payload.get("company_name") or self.customer_name,
            "company_vat": request_vat,
            "issued_at": fields.Datetime.now().isoformat(),
            "maintenance_active": bool(self.maintenance_active),
            "maintenance_until": self.maintenance_until.isoformat() if self.maintenance_until else False,
            "support_plan": self.support_plan or "",
            "features": self._features_payload(requested_features),
        }
        signature = self._sign_payload(payload)
        self.write(
            {
                "status": "active" if self.status == "draft" else self.status,
                "last_request_at": fields.Datetime.now(),
                "last_issued_at": fields.Datetime.now(),
            }
        )
        return {"payload": payload, "signature": signature}


class AE360LicenseContractFeature(models.Model):
    _name = "ae360.license.contract.feature"
    _description = "Funcion contratada AE360"
    _order = "code"

    contract_id = fields.Many2one("ae360.license.contract", required=True, ondelete="cascade")
    code = fields.Char(required=True)
    name = fields.Char(required=True)
    enabled = fields.Boolean(default=True)
    valid_until = fields.Date(string="Vigente hasta")
