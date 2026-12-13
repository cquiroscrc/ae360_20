# -*- coding: utf-8 -*-
"""Construcción del ``ContextoValidacionFeV44`` para reglas Hacienda con datos de Odoo."""

from decimal import ROUND_HALF_UP, Decimal

from odoo import api, models

from odoo.addons.ae360_fe.cr_fe_services.validation import catalogos_fe_hacienda_cr as cat_fe
from odoo.addons.ae360_fe.cr_fe_services.validation.contexto_validacion_fe_v44 import ContextoValidacionFeV44


def _texto_heuristico_cabys(env, codigo: str) -> str:
    codigo = (codigo or "").strip()
    if len(codigo) != 13:
        return ""
    registro = env["l10n_cr.cabys.catalog"].sudo().search([("codigo", "=", codigo), ("active", "=", True)], limit=1)
    if not registro:
        return ""
    partes = [
        registro.descripcion or "",
        registro.categoria_descripcion_path or "",
        registro.categoria_codigo_path or "",
        registro.nota_incluye or "",
        registro.nota_excluye or "",
        registro.impuesto_raw or "",
    ]
    return " ".join(partes).lower()


class Ae360FeValidacionContexto(models.AbstractModel):
    _name = "ae360.fe.validacion.contexto"
    _description = "Contexto validación XML FE v4.4 (catálogos Odoo)"

    @api.model
    def construir_contexto_validacion_fe_v44(self) -> ContextoValidacionFeV44:
        """
        Arma callbacks sobre ``env`` actual.

        La existencia de cada ``CodigoCABYS`` de 13 dígitos se valida contra
        ``l10n_cr.cabys.catalog`` (sincronizado desde el XLSX oficial BCCR, mismo origen
        que documenta Hacienda para el clasificador). Las reglas que exigen VIN,
        registro de medicamento, forma farmacéutica o surtido usan texto del propio
        registro CABYS (descripción, jerarquía, notas Incluye/Excluye del Excel si vienen
        en columnas reconocidas, impuesto).
        """
        env = self.env
        modelo_cabys = env["l10n_cr.cabys.catalog"].sudo()
        modelo_formas_farmaceuticas = env["l10n_cr.forma.farmaceutica"].sudo()

        def cabys_esta_en_catalogo_local(codigo: str) -> bool:
            c = (codigo or "").strip()
            if len(c) != 13 or not c.isdigit():
                return False
            return bool(modelo_cabys.search_count([("codigo", "=", c), ("active", "=", True)]))

        def forma_farmaceutica_codigo_valido(codigo: str) -> bool:
            c = (codigo or "").strip()
            if len(c) != 3:
                return False
            return bool(modelo_formas_farmaceuticas.search_count([("codigo", "=", c)]))

        def cabys_requiere_forma_farmaceutica(codigo: str) -> bool:
            texto = _texto_heuristico_cabys(env, codigo)
            if not texto:
                return False
            claves = (
                "medicamento",
                "farmac",
                "principio activo",
                "drog",
                "vitamin",
                "suplemento",
                "salud",
                "registro sanitario",
            )
            return any(k in texto for k in claves)

        def cabys_requiere_registro_medicamento(codigo: str) -> bool:
            return cabys_requiere_forma_farmaceutica(codigo)

        def cabys_requiere_numero_vin_serie(codigo: str) -> bool:
            texto = _texto_heuristico_cabys(env, codigo)
            if not texto:
                return False
            claves = (
                "vehículo",
                "vehiculo",
                "automot",
                "transporte",
                "aeronave",
                "embarcación",
                "embarcacion",
                "motocicleta",
                "remolque",
                "chasis",
                "vin",
            )
            return any(k in texto for k in claves)

        def cabys_requiere_detalle_surtido(codigo: str) -> bool:
            texto = _texto_heuristico_cabys(env, codigo)
            if not texto:
                return False
            claves = (
                "surtido",
                "combo",
                "paquete",
                "multicomponente",
                "assortment",
                "kit",
            )
            return any(k in texto for k in claves)

        def tarifas_iva_xml_nota_8_1_por_codigo(codigo_tarifa: str) -> frozenset[Decimal]:
            """Percentages allowed in XML «Tarifa» for this Note 8.1 tariff code (Odoo first, then annex)."""
            c = (codigo_tarifa or "").strip()
            if not c:
                return frozenset()
            q = Decimal("0.01")
            Tax = env["account.tax"].sudo()
            company = env.company
            taxes = Tax.search(
                [
                    ("l10n_cr_codigo_impuesto", "in", ("01", "07")),
                    ("l10n_cr_codigo_tarifa", "=", c),
                    ("amount_type", "=", "percent"),
                    "|",
                    ("company_id", "=", False),
                    ("company_id", "=", company.id),
                ]
            )
            amounts: set[Decimal] = set()
            for impuesto in taxes:
                amounts.add(Decimal(str(impuesto.amount)).quantize(q, rounding=ROUND_HALF_UP))
            if amounts:
                return frozenset(amounts)
            esperado = cat_fe.porcentaje_tarifa_xml_esperado_nota_8_1(c)
            if esperado is None:
                return frozenset()
            return frozenset({esperado.quantize(q, rounding=ROUND_HALF_UP)})

        modelo_tipo_documento_oc = env["l10n_cr.tipo_documento_otros_cargos_fe"].sudo()
        modelo_unidad_medida_fe = env["l10n_cr.unidad_medida_fe"].sudo()
        modelo_tipo_codigo_comercial_fe = env["l10n_cr.tipo_codigo_comercial_fe"].sudo()

        def tipo_documento_oc_nota_16_valido(codigo: str) -> bool:
            c = (codigo or "").strip()
            if len(c) != 2:
                return False
            return bool(
                modelo_tipo_documento_oc.search_count([("codigo", "=", c), ("activo", "=", True)])
            )

        def unidad_medida_fe_codigo_valido(codigo: str) -> bool:
            c = (codigo or "").strip()
            if not c:
                return False
            return bool(modelo_unidad_medida_fe.search_count([("codigo", "=", c), ("activo", "=", True)]))

        def tipo_codigo_comercial_fe_codigo_valido(codigo: str) -> bool:
            c = (codigo or "").strip()
            if len(c) != 2 or not c.isdigit():
                return False
            return bool(
                modelo_tipo_codigo_comercial_fe.search_count([("codigo", "=", c), ("activo", "=", True)])
            )

        modelo_codigo_catalogo = env["l10n_cr.codigo_catalogo_fe"].sudo()
        modelo_familia = env["l10n_cr.catalogo_familia_fe"].sudo()

        def codigo_catalogo_fe_valido(familia_clave: str, codigo: str) -> bool:
            clave = (familia_clave or "").strip()
            c = (codigo or "").strip()
            if not clave or not c:
                return False
            familia = modelo_familia.search([("codigo", "=", clave)], limit=1)
            if not familia:
                return False
            return bool(
                modelo_codigo_catalogo.search_count(
                    [("familia_id", "=", familia.id), ("codigo", "=", c), ("activo", "=", True)]
                )
            )

        return ContextoValidacionFeV44(
            cabys_esta_en_catalogo_local=cabys_esta_en_catalogo_local,
            cabys_requiere_forma_farmaceutica=cabys_requiere_forma_farmaceutica,
            cabys_requiere_detalle_surtido=cabys_requiere_detalle_surtido,
            cabys_requiere_numero_vin_serie=cabys_requiere_numero_vin_serie,
            cabys_requiere_registro_medicamento=cabys_requiere_registro_medicamento,
            forma_farmaceutica_codigo_valido=forma_farmaceutica_codigo_valido,
            tarifas_iva_xml_nota_8_1_por_codigo=tarifas_iva_xml_nota_8_1_por_codigo,
            tipo_documento_oc_nota_16_valido=tipo_documento_oc_nota_16_valido,
            unidad_medida_fe_codigo_valido=unidad_medida_fe_codigo_valido,
            tipo_codigo_comercial_fe_codigo_valido=tipo_codigo_comercial_fe_codigo_valido,
            codigo_catalogo_fe_valido=codigo_catalogo_fe_valido,
        )
