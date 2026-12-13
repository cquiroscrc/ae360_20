# -*- coding: utf-8 -*-
"""
API HTTP de emisión de licencias (auth por X-AE360-API-Key).

En producción se recomienda exponer estas rutas solo en red interna o VPN y
aplicar límite de tasa (p. ej. `limit_req` en nginx) frente a abuso o fuerza bruta.
"""
from odoo import http
from odoo.http import request


class AE360LicenseApiController(http.Controller):
    def _json_response(self, payload, status=200):
        return request.make_json_response(payload, status=status)

    def _authorize(self):
        expected = request.env["ir.config_parameter"].sudo().get_param("ae360_license_server.api_key") or ""
        provided = request.httprequest.headers.get("X-AE360-API-Key", "")
        return bool(expected) and provided == expected

    def _load_contract(self, body):
        contract_ref = (body.get("contract_ref") or "").strip()
        if not contract_ref:
            return None
        return request.env["ae360.license.contract"].sudo().search([("contract_ref", "=", contract_ref)], limit=1)

    @http.route("/ae360/api/license/issue", type="http", auth="none", methods=["POST"], csrf=False)
    def issue_license(self, **kwargs):
        if not self._authorize():
            return self._json_response({"ok": False, "error": "Unauthorized"}, status=401)
        body = request.httprequest.get_json(force=True, silent=True) or {}
        contract = self._load_contract(body)
        if not contract:
            return self._json_response({"ok": False, "error": "Contrato no encontrado"}, status=404)
        try:
            data = contract.issue_signed_license(body)
        except Exception as exc:
            return self._json_response({"ok": False, "error": str(exc)}, status=400)
        return self._json_response({"ok": True, **data})

    @http.route("/ae360/api/license/renew", type="http", auth="none", methods=["POST"], csrf=False)
    def renew_license(self, **kwargs):
        if not self._authorize():
            return self._json_response({"ok": False, "error": "Unauthorized"}, status=401)
        body = request.httprequest.get_json(force=True, silent=True) or {}
        contract = self._load_contract(body)
        if not contract:
            return self._json_response({"ok": False, "error": "Contrato no encontrado"}, status=404)
        try:
            data = contract.issue_signed_license(body)
        except Exception as exc:
            return self._json_response({"ok": False, "error": str(exc)}, status=400)
        return self._json_response({"ok": True, **data})

    @http.route("/ae360/api/license/public-key", type="http", auth="none", methods=["GET"], csrf=False)
    def public_key(self, **kwargs):
        public_key = request.env["ir.config_parameter"].sudo().get_param("ae360_license_server.public_key_pem") or ""
        return self._json_response({"ok": bool(public_key), "public_key": public_key})
