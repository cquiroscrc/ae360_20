# -*- coding: utf-8 -*-

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class AE360PrintDefault(models.Model):
    _name = "ae360.print.default"
    _description = "Preferencia de impresora por contexto"
    _order = "company_id, user_id, context_key"

    company_id = fields.Many2one("res.company", string="Compañía", required=True, default=lambda self: self.env.company)
    user_id = fields.Many2one("res.users", string="Usuario")
    context_key = fields.Char(string="Contexto", required=True)
    impresora_id = fields.Many2one("ae360.impresora", string="Impresora", required=True, ondelete="cascade")

    _sql_constraints = [
        (
            "uniq_print_default_scope",
            "unique(company_id, user_id, context_key)",
            "Ya existe una preferencia de impresión para esta compañía/usuario/contexto.",
        )
    ]

    @api.constrains("impresora_id", "company_id")
    def _check_company_match(self):
        for rec in self:
            if rec.impresora_id and rec.impresora_id.company_id != rec.company_id:
                raise ValidationError("La impresora debe pertenecer a la misma compañía de la preferencia.")

    @api.model
    def get_default_printer(self, company_id, user_id, context_key):
        user_pref = self.search([
            ("company_id", "=", company_id),
            ("user_id", "=", user_id),
            ("context_key", "=", context_key),
        ], limit=1)
        if user_pref:
            return user_pref.impresora_id

        company_pref = self.search([
            ("company_id", "=", company_id),
            ("user_id", "=", False),
            ("context_key", "=", context_key),
        ], limit=1)
        return company_pref.impresora_id

    @api.model
    def remember_selection(self, company_id, user_id, context_key, impresora_id):
        user_pref = self.search([
            ("company_id", "=", company_id),
            ("user_id", "=", user_id),
            ("context_key", "=", context_key),
        ], limit=1)
        if user_pref:
            user_pref.write({"impresora_id": impresora_id})
            return

        company_pref = self.search([
            ("company_id", "=", company_id),
            ("user_id", "=", False),
            ("context_key", "=", context_key),
        ], limit=1)

        if company_pref:
            if company_pref.impresora_id.id != impresora_id:
                self.create({
                    "company_id": company_id,
                    "user_id": user_id,
                    "context_key": context_key,
                    "impresora_id": impresora_id,
                })
            return

        self.create({
            "company_id": company_id,
            "user_id": False,
            "context_key": context_key,
            "impresora_id": impresora_id,
        })
