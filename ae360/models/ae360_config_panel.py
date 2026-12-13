# -*- coding: utf-8 -*-
from odoo import _, api, models
from odoo.exceptions import AccessError


class Ae360ConfigPanel(models.AbstractModel):
    _name = "ae360.config.panel"
    _description = "Panel de configuración AE360"

    MODULOS_AE360 = (
        "ae360_cash_register",
        "ae360_simple_expense",
        "ae360_fe",
        "ae360_fe_reception",
        "ae360_print",
        "ae360_product_image_admin",
        "product_search_mask_base",
    )

    @api.model
    def _usuario_puede_panel(self):
        return self.env.user.has_group(
            "base.group_system"
        ) or self.env.user.has_group("account.group_account_manager")

    @api.model
    def _usuario_puede_dashboard_ae360(self):
        """Acceso al dashboard AE360 (configuración u operación según rol)."""
        return self._usuario_puede_panel()

    @api.model
    def _modulos_instalados(self):
        modules = self.env["ir.module.module"].sudo().search(
            [("name", "in", self.MODULOS_AE360), ("state", "=", "installed")]
        )
        return {module.name: True for module in modules}

    @api.model
    def obtener_dashboard_inicial(self):
        if not self._usuario_puede_dashboard_ae360():
            raise AccessError(_("No tiene permiso para la configuración AE360."))
        modulos = self._modulos_instalados()
        data = {
            "es_administrador": self.env.user.has_group("base.group_system"),
            "modulos": modulos,
            "modulos_lista": sorted(modulos.keys()),
            "pestanas": self._obtener_pestanas(modulos),
            "base_datos": self.env.cr.dbname,
        }
        if modulos.get("ae360_print"):
            data["config_impresion"] = self._obtener_config_impresion()
        if modulos.get("ae360_product_image_admin"):
            data["config_imagenes"] = self._obtener_config_imagenes()
        if modulos.get("product_search_mask_base"):
            data["config_busqueda"] = self._obtener_config_busqueda()
        return data

    @api.model
    def _obtener_pestanas(self, modulos):
        pestanas = []
        if modulos.get("ae360_cash_register"):
            pestanas.append({"id": "cajas", "label": _("Cajas AE360"), "visible": True})
        if modulos.get("ae360_print"):
            pestanas.append({"id": "impresion", "label": _("Impresión"), "visible": True})
        if modulos.get("ae360_product_image_admin"):
            pestanas.append({"id": "imagenes", "label": _("Imágenes"), "visible": True})
        if modulos.get("product_search_mask_base"):
            pestanas.append({"id": "busqueda", "label": _("Búsqueda avanzada"), "visible": True})
        return pestanas

    # ── Impresión ──

    @api.model
    def _obtener_config_impresion(self):
        c = self.env.company
        return {
            "nombre_comercial_ticket": c.ae360_nombre_comercial_ticket or "",
            "ticket_razon_social": c.ae360_ticket_razon_social or "",
            "ticket_texto_legal": c.ae360_ticket_texto_legal or "",
            "ticket_ancho_papel": c.ae360_ticket_ancho_papel or "80",
            "etiqueta_simbologia": c.ae360_etiqueta_simbologia or "code128",
            "etiqueta_dato_origen": c.ae360_etiqueta_dato_origen or "default_code",
            "etiqueta_ancho_mm": c.ae360_etiqueta_ancho_mm or 50.0,
            "etiqueta_alto_mm": c.ae360_etiqueta_alto_mm or 30.0,
            "etiqueta_dpi": c.ae360_etiqueta_dpi or "203",
            "etiqueta_alto_barcode_dots": c.ae360_etiqueta_alto_barcode_dots or 80,
            "print_ws_port": c.ae360_print_ws_port or 8765,
            "print_polling_interval": c.ae360_print_polling_interval or 30,
            "print_auto_register": c.ae360_print_auto_register or False,
            "print_job_retention_days": c.ae360_print_job_retention_days or 7,
        }

    @api.model
    def guardar_config_impresion(self, valores):
        if not self._usuario_puede_panel():
            raise AccessError(_("No tiene permiso."))
        if not isinstance(valores, dict):
            raise AccessError(_("Datos inválidos."))
        c = self.env.company
        campos = {}
        MAPA = {
            "nombre_comercial_ticket": "ae360_nombre_comercial_ticket",
            "ticket_razon_social": "ae360_ticket_razon_social",
            "ticket_texto_legal": "ae360_ticket_texto_legal",
            "ticket_ancho_papel": "ae360_ticket_ancho_papel",
            "etiqueta_simbologia": "ae360_etiqueta_simbologia",
            "etiqueta_dato_origen": "ae360_etiqueta_dato_origen",
            "etiqueta_ancho_mm": "ae360_etiqueta_ancho_mm",
            "etiqueta_alto_mm": "ae360_etiqueta_alto_mm",
            "etiqueta_dpi": "ae360_etiqueta_dpi",
            "etiqueta_alto_barcode_dots": "ae360_etiqueta_alto_barcode_dots",
            "print_ws_port": "ae360_print_ws_port",
            "print_polling_interval": "ae360_print_polling_interval",
            "print_auto_register": "ae360_print_auto_register",
            "print_job_retention_days": "ae360_print_job_retention_days",
        }
        for js_key, odoo_field in MAPA.items():
            if js_key in valores:
                campos[odoo_field] = valores[js_key]
        if campos:
            c.sudo().write(campos)
        return True

    # ── Imágenes ──

    @api.model
    def _obtener_config_imagenes(self):
        ICP = self.env["ir.config_parameter"].sudo()
        return {
            "ruta_origen": ICP.get_param(
                "ae360_product_image_admin.ruta_origen", "/mnt/subida_cat"
            ) or "/mnt/subida_cat",
            "sufijos_comerciales": ICP.get_param("ae360_product_image_admin.sufijos_comerciales", "EU,GR,TW,ZL,JP"),
            "cron_activo": ICP.get_param("ae360_product_image_admin.cron_activo", "") == "True",
            "emparejar_tras_sincronizacion": ICP.get_param("ae360_product_image_admin.emparejar_tras_sincronizacion", "True") == "True",
        }

    @api.model
    def guardar_config_imagenes(self, valores):
        if not self._usuario_puede_panel():
            raise AccessError(_("No tiene permiso."))
        if not isinstance(valores, dict):
            raise AccessError(_("Datos inválidos."))
        ICP = self.env["ir.config_parameter"].sudo()
        MAPA = {
            "ruta_origen": "ae360_product_image_admin.ruta_origen",
            "sufijos_comerciales": "ae360_product_image_admin.sufijos_comerciales",
            "cron_activo": "ae360_product_image_admin.cron_activo",
            "emparejar_tras_sincronizacion": "ae360_product_image_admin.emparejar_tras_sincronizacion",
        }
        for js_key, param_key in MAPA.items():
            if js_key in valores:
                ICP.set_param(param_key, str(valores[js_key]))
        return True

    @api.model
    def accion_sincronizar_imagenes(self):
        if not self._usuario_puede_panel():
            raise AccessError(_("No tiene permiso."))
        return self.env["ae360.imagen.catalogo"]._sincronizar_desde_ruta()

    @api.model
    def accion_emparejar_imagenes(self):
        if not self._usuario_puede_panel():
            raise AccessError(_("No tiene permiso."))
        return self.env["ae360.imagen.catalogo"].accion_emparejar_productos_y_notificar()

    # ── Búsqueda avanzada ──

    @api.model
    def _obtener_config_busqueda(self):
        ICP = self.env["ir.config_parameter"].sudo()
        return {
            "default_mode": ICP.get_param("product_search_mask.default_mode", "auto"),
            "advanced_search_default": ICP.get_param("product_search_mask.advanced_search_default", "False") == "True",
            "min_chars": int(ICP.get_param("product_search_mask.min_chars", "2")),
            "allow_mode_switch": ICP.get_param("product_search_mask.allow_mode_switch", "True") == "True",
            "auto_fallback": ICP.get_param("product_search_mask.auto_fallback", "True") == "True",
            "show_context_hint": ICP.get_param("product_search_mask.show_context_hint", "True") == "True",
        }

    @api.model
    def guardar_config_busqueda(self, valores):
        if not self._usuario_puede_panel():
            raise AccessError(_("No tiene permiso."))
        if not isinstance(valores, dict):
            raise AccessError(_("Datos inválidos."))
        ICP = self.env["ir.config_parameter"].sudo()
        MAPA = {
            "default_mode": ("product_search_mask.default_mode", str),
            "advanced_search_default": ("product_search_mask.advanced_search_default", lambda v: "True" if v else "False"),
            "min_chars": ("product_search_mask.min_chars", lambda v: str(int(v))),
            "allow_mode_switch": ("product_search_mask.allow_mode_switch", lambda v: "True" if v else "False"),
            "auto_fallback": ("product_search_mask.auto_fallback", lambda v: "True" if v else "False"),
            "show_context_hint": ("product_search_mask.show_context_hint", lambda v: "True" if v else "False"),
        }
        for js_key, (param_key, conv) in MAPA.items():
            if js_key in valores:
                ICP.set_param(param_key, conv(valores[js_key]))
        return True
