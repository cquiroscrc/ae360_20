# -*- coding: utf-8 -*-
from odoo import fields, models


class ProductProduct(models.Model):
    _inherit = "product.product"

    l10n_cr_cabys = fields.Char(
        related="product_tmpl_id.l10n_cr_cabys",
        string="Código CABYS",
        readonly=False,
    )
