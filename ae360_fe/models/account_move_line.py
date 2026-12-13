# -*- coding: utf-8 -*-
"""Campos FE CR y columnas de info comercial en líneas de factura."""

import re

from odoo import api, fields, models

_DESC_SALE_PATTERNS = {
    "marca": re.compile(r"^Marca:\s*.+$", re.MULTILINE | re.IGNORECASE),
    "costo_usd": re.compile(r"^Costo USD:\s*.+$", re.MULTILINE | re.IGNORECASE),
    "ubicacion": re.compile(r"^Ubicaci[óo]n:\s*.+$", re.MULTILINE | re.IGNORECASE),
    "descuento": re.compile(r"^Descuento:\s*.+$", re.MULTILINE | re.IGNORECASE),
}
_CABYS_LINE = re.compile(r"^CABYS:\s*.+$", re.MULTILINE | re.IGNORECASE)


def _parse_product_description_sale(text):
    """Extrae Marca / Costo USD / Ubicación / Descuento del campo description_sale."""
    if not text:
        return {}
    if isinstance(text, dict):
        text = next(iter(text.values()), "")
    parsed = {}
    for key, pattern in _DESC_SALE_PATTERNS.items():
        match = pattern.search(str(text).strip())
        if match:
            parsed[key] = match.group(0).split(":", 1)[1].strip()
    return parsed


def _description_sale_as_text(product):
    if not product:
        return ""
    desc = product.description_sale or ""
    if isinstance(desc, dict):
        lang = product.env.lang or "es_CR"
        desc = desc.get(lang) or desc.get("es_CR") or desc.get("en_US") or next(iter(desc.values()), "")
    return str(desc).strip()


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    @api.model
    def _selection_l10n_cr_tipo_descuento(self):
        return self.env["l10n_cr.codigo_catalogo_fe"].tuplas_selection_por_clave_familia(
            "nota20_tipo_descuento"
        )

    l10n_cr_tipo_descuento = fields.Selection(
        selection="_selection_l10n_cr_tipo_descuento",
        string="Tipo descuento FE",
        help="Catálogo en Odoo: «Códigos catálogo FE» → familia nota20_tipo_descuento (Nota 20).",
    )
    l10n_cr_numero_vin_serie = fields.Char(
        string="VIN / N.° serie",
        size=17,
        help="Obligatorio para CABYS de medios de transporte (Nota 6 FE). Máximo 17 caracteres.",
    )

    legacy_default_code = fields.Char(
        string="Cód. origen legado",
        index=True,
        copy=False,
        help="default_code original del legado cuando la línea usa un producto sustituto "
        "(artículos borrados a propósito). El comparador de migración usa este código.",
    )
    ae360_line_marca = fields.Char(
        string="Marca",
        compute="_compute_ae360_line_product_info",
        readonly=True,
    )
    ae360_line_costo_usd = fields.Char(
        string="Costo USD",
        compute="_compute_ae360_line_product_info",
        readonly=True,
    )
    ae360_line_ubicacion = fields.Char(
        string="Ubicación",
        compute="_compute_ae360_line_product_info",
        readonly=True,
    )
    ae360_line_descuento_info = fields.Char(
        string="Desc. info",
        compute="_compute_ae360_line_product_info",
        readonly=True,
    )

    @api.depends("product_id", "product_id.description_sale")
    def _compute_ae360_line_product_info(self):
        for line in self:
            info = _parse_product_description_sale(
                _description_sale_as_text(line.product_id) if line.product_id else ""
            )
            line.ae360_line_marca = info.get("marca") or ""
            line.ae360_line_costo_usd = info.get("costo_usd") or ""
            line.ae360_line_ubicacion = info.get("ubicacion") or ""
            line.ae360_line_descuento_info = info.get("descuento") or ""

    @api.model
    def _ae360_extra_lines_are_product_metadata(cls, extra_text):
        """True si las líneas tras el nombre del producto son metadatos de description_sale."""
        if not extra_text or not extra_text.strip():
            return False
        for raw in extra_text.split("\n"):
            line = raw.strip()
            if not line:
                continue
            if _CABYS_LINE.match(line):
                continue
            if any(pattern.match(line) for pattern in _DESC_SALE_PATTERNS.values()):
                continue
            return False
        return True

    def _ae360_is_auto_product_description(self, name, product):
        """True si name es el producto + description_sale (legado bajo la columna Producto)."""
        if not product:
            return not name
        display = product.display_name
        if not name or name == display:
            return True
        desc = _description_sale_as_text(product)
        if desc and name == f"{display}\n{desc}":
            return True
        if name.startswith(display + "\n"):
            return self._ae360_extra_lines_are_product_metadata(name[len(display) + 1 :])
        return False

    def _ae360_sale_product_display_name(self, line):
        lang = line.partner_id.lang
        product = line.product_id.with_context(lang=lang) if lang else line.product_id
        return product.display_name

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._ae360_apply_clean_product_line_names()
        return records

    def write(self, vals):
        res = super().write(vals)
        if "name" not in vals and not self.env.context.get("ae360_skip_clean_line_name"):
            self._ae360_apply_clean_product_line_names()
        return res

    def _ae360_apply_clean_product_line_names(self):
        """Persiste name sin metadatos duplicados (columnas Marca/Costo/Ubicación)."""
        candidates = self.filtered(
            lambda line: (
                line.journal_id.type == "sale"
                and line.display_type == "product"
                and line.product_id
                and line.move_id.inalterable_hash is False
            )
        )
        for line in candidates:
            display = line._ae360_sale_product_display_name(line)
            if line.product_id != line._origin.product_id or not line.name:
                if line.name != display:
                    super(AccountMoveLine, line.with_context(ae360_skip_clean_line_name=True)).write(
                        {"name": display}
                    )
            elif line._ae360_is_auto_product_description(line.name, line.product_id):
                if line.name != display:
                    super(AccountMoveLine, line.with_context(ae360_skip_clean_line_name=True)).write(
                        {"name": display}
                    )

    @api.depends("product_id", "move_id.ref", "move_id.payment_reference")
    def _compute_name(self):
        """No concatenar description_sale bajo el producto; va en columnas dedicadas."""
        sale_product_lines = self.filtered(
            lambda line: (
                line.journal_id.type == "sale"
                and line.display_type == "product"
                and line.product_id
                and line.move_id.inalterable_hash is False
            )
        )
        other_lines = self - sale_product_lines
        if other_lines:
            super(AccountMoveLine, other_lines)._compute_name()
        for line in sale_product_lines:
            display = line._ae360_sale_product_display_name(line)
            origin_product = line._origin.product_id
            product = line.product_id
            if (
                product != origin_product
                or not line.name
                or line._ae360_is_auto_product_description(line.name, product)
                or line._ae360_is_auto_product_description(line._origin.name, origin_product or product)
            ):
                line.name = display


    @api.onchange("product_id")
    def _onchange_product_id_l10n_cr_vin(self):
        if self.product_id and not self.l10n_cr_numero_vin_serie:
            vin = (self.product_id.product_tmpl_id.l10n_cr_numero_vin_serie or "").strip()
            if vin:
                self.l10n_cr_numero_vin_serie = vin
