# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ProductTemplate(models.Model):
    _inherit = "product.template"

    l10n_cr_cabys_catalog_id = fields.Many2one(
        "l10n_cr.cabys.catalog",
        string="Catálogo CABYS",
        ondelete="set null",
        help="Registro del catálogo CABYS sincronizado localmente.",
    )
    l10n_cr_cabys = fields.Char(
        string="Código CABYS",
        help="Código del clasificador CABYS (13 dígitos).",
    )
    l10n_cr_cabys_descripcion = fields.Char(
        related="l10n_cr_cabys_catalog_id.descripcion",
        string="Descripción CABYS",
        readonly=True,
    )
    l10n_cr_cabys_impuesto = fields.Char(
        related="l10n_cr_cabys_catalog_id.impuesto_raw",
        string="Impuesto CABYS",
        readonly=True,
    )

    @api.model
    def _seleccion_l10n_cr_unidad_medida_fe(self):
        """Opciones desde ``l10n_cr.unidad_medida_fe`` (activos; si no hay, todos; si tabla vacía, mínimo ``Sp``)."""
        modelo = self.env["l10n_cr.unidad_medida_fe"].sudo()
        activos = modelo.search([("activo", "=", True)], order="secuencia, codigo")
        if activos:
            return [(r.codigo, f"{r.codigo} – {r.descripcion}") for r in activos]
        todos = modelo.search([], order="secuencia, codigo", limit=500)
        if todos:
            return [(r.codigo, f"{r.codigo} – {r.descripcion}") for r in todos]
        return [("Sp", "Sp – Servicio profesional")]

    @api.model
    def _seleccion_l10n_cr_tipo_codigo_producto_fe(self):
        """Opciones desde ``l10n_cr.tipo_codigo_comercial_fe`` (activos; si no hay, todos; si tabla vacía, mínimo ``01``)."""
        modelo = self.env["l10n_cr.tipo_codigo_comercial_fe"].sudo()
        activos = modelo.search([("activo", "=", True)], order="secuencia, codigo")
        if activos:
            return [(r.codigo, f"{r.codigo} – {r.descripcion}") for r in activos]
        todos = modelo.search([], order="secuencia, codigo", limit=100)
        if todos:
            return [(r.codigo, f"{r.codigo} – {r.descripcion}") for r in todos]
        return [("01", "01 – Código del producto del vendedor")]

    l10n_cr_unidad_medida = fields.Selection(
        selection="_seleccion_l10n_cr_unidad_medida_fe",
        string="Unidad de medida FE (Hacienda)",
        default="Sp",
        help="Código según catálogo Nota 15 (mantenimiento en Configuración FE). Se envía en el XML del comprobante.",
    )
    l10n_cr_tipo_codigo_producto = fields.Selection(
        selection="_seleccion_l10n_cr_tipo_codigo_producto_fe",
        string="Tipo código producto FE",
        default="01",
        help="Código según catálogo Nota 12 (mantenimiento en Configuración FE). Se envía en «CodigoComercial/Tipo».",
    )
    l10n_cr_forma_farmaceutica_id = fields.Many2one(
        "l10n_cr.forma.farmaceutica",
        string="Forma farmacéutica FE",
        ondelete="set null",
        help="Aplica para productos farmacéuticos. Código según catálogo Hacienda CR (Nota 19 V4.4).",
    )
    l10n_cr_numero_vin_serie = fields.Char(
        string="VIN / N.° serie (FE)",
        size=17,
        help="Valor por defecto para líneas de factura cuando el CABYS exige «NumeroVINoSerie» (Nota 6).",
    )

    @api.constrains("l10n_cr_unidad_medida", "l10n_cr_tipo_codigo_producto")
    def _validar_selecciones_fe_en_catalogo(self):
        modelo_unidad = self.env["l10n_cr.unidad_medida_fe"].sudo()
        modelo_tipo = self.env["l10n_cr.tipo_codigo_comercial_fe"].sudo()
        for plantilla in self:
            cod_um = plantilla.l10n_cr_unidad_medida
            if cod_um and not modelo_unidad.search_count([("codigo", "=", cod_um)]):
                raise ValidationError(
                    _(
                        "La unidad de medida FE «%(cod)s» no existe en el catálogo. "
                        "Revise Configuración FE → Unidades de medida (Nota 15)."
                    )
                    % {"cod": cod_um}
                )
            cod_tipo = plantilla.l10n_cr_tipo_codigo_producto
            if cod_tipo and not modelo_tipo.search_count([("codigo", "=", cod_tipo)]):
                raise ValidationError(
                    _(
                        "El tipo código producto FE «%(cod)s» no existe en el catálogo. "
                        "Revise Configuración FE → Tipo código comercial (Nota 12)."
                    )
                    % {"cod": cod_tipo}
                )

    @api.model
    def _l10n_cr_preparar_vals_cabys(self, valores):
        valores = dict(valores)
        Catalogo = self.env["l10n_cr.cabys.catalog"]

        if "l10n_cr_cabys_catalog_id" in valores:
            catalogo = Catalogo.browse(valores["l10n_cr_cabys_catalog_id"])
            if catalogo.exists():
                valores["l10n_cr_cabys"] = catalogo.codigo
            elif "l10n_cr_cabys" not in valores:
                valores["l10n_cr_cabys"] = False

        if "l10n_cr_cabys" in valores:
            codigo = (valores.get("l10n_cr_cabys") or "").strip()
            valores["l10n_cr_cabys"] = codigo or False
            if codigo:
                catalogo = Catalogo.search([("codigo", "=", codigo)], limit=1)
                valores["l10n_cr_cabys_catalog_id"] = catalogo.id or False
            elif "l10n_cr_cabys_catalog_id" not in valores:
                valores["l10n_cr_cabys_catalog_id"] = False

        return valores

    @api.model_create_multi
    def create(self, vals_list):
        vals_list = [self._l10n_cr_preparar_vals_cabys(v) for v in vals_list]
        return super().create(vals_list)

    def write(self, valores):
        return super().write(self._l10n_cr_preparar_vals_cabys(valores))

    @api.onchange("l10n_cr_cabys_catalog_id")
    def _onchange_l10n_cr_cabys_catalog_id(self):
        for plantilla in self:
            plantilla.l10n_cr_cabys = (
                plantilla.l10n_cr_cabys_catalog_id.codigo
                if plantilla.l10n_cr_cabys_catalog_id
                else False
            )
