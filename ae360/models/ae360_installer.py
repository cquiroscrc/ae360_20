# -*- coding: utf-8 -*-
import time

import psycopg2

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class AE360InstallerWizard(models.TransientModel):
    _name = "ae360.installer.wizard"
    _description = "Asistente AE360"
    _rec_name = "name"

    name = fields.Char(default="Instalador AE360", required=True)

    install_busqueda_avanzada = fields.Boolean(string="Búsqueda Avanzada (Paticas)", default=True)
    install_busqueda_avanzada_pos = fields.Boolean(string="Búsqueda Avanzada en POS", default=False)
    install_imagenes = fields.Boolean(string="Administrador de Imágenes", default=False)
    install_fe = fields.Boolean(string="Facturación Electrónica CR", default=True)
    install_recepcion = fields.Boolean(string="Recepción de Comprobantes CR", default=True)
    install_impresion = fields.Boolean(string="Impresión AE360", default=False)
    install_cash_register = fields.Boolean(string="Cajas AE360", default=True)
    install_simple_expense = fields.Boolean(string="Gastos y cierre de sesión", default=True)

    fe_state = fields.Selection(
        selection=[
            ("installed", "Instalado"),
            ("to_install", "Listo para instalar"),
            ("missing", "No encontrado"),
        ],
        compute="_compute_module_states",
    )
    busqueda_pos_state = fields.Selection(
        selection=[
            ("installed", "Instalado"),
            ("to_install", "Listo para instalar"),
            ("missing", "No encontrado"),
        ],
        compute="_compute_module_states",
    )
    reception_state = fields.Selection(
        selection=[
            ("installed", "Instalado"),
            ("to_install", "Listo para instalar"),
            ("missing", "No encontrado"),
        ],
        compute="_compute_module_states",
    )
    imagenes_state = fields.Selection(
        selection=[
            ("installed", "Instalado"),
            ("to_install", "Listo para instalar"),
            ("missing", "No encontrado"),
        ],
        compute="_compute_module_states",
    )

    busqueda_state = fields.Selection(
        selection=[
            ("installed", "Instalado"),
            ("to_install", "Listo para instalar"),
            ("missing", "No encontrado"),
        ],
        compute="_compute_module_states",
    )
    estado_impresion = fields.Selection(
        selection=[
            ("installed", "Instalado"),
            ("to_install", "Listo para instalar"),
            ("missing", "No encontrado"),
        ],
        compute="_compute_module_states",
    )
    cash_register_state = fields.Selection(
        selection=[
            ("installed", "Instalado"),
            ("to_install", "Listo para instalar"),
            ("missing", "No encontrado"),
        ],
        compute="_compute_module_states",
    )
    simple_expense_state = fields.Selection(
        selection=[
            ("installed", "Instalado"),
            ("to_install", "Listo para instalar"),
            ("missing", "No encontrado"),
        ],
        compute="_compute_module_states",
    )

    @api.model
    def _ae360_cash_module_name(self):
        """Nombre del módulo de cajas (renombrado desde ae360_custom_payment)."""
        module_model = self._ae360_modulo_modelo()
        if module_model.search([("name", "=", "ae360_cash_register")], limit=1):
            return "ae360_cash_register"
        if module_model.search([("name", "=", "ae360_custom_payment")], limit=1):
            return "ae360_custom_payment"
        return "ae360_cash_register"

    @api.model
    def _ae360_modulo_modelo(self):
        """Búsquedas de componentes protegidos: requiere contexto que desactiva el filtro de Apps."""
        return self.env["ir.module.module"].sudo().with_context(ae360_installer_allow_modules=True)

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        module_model = self._ae360_modulo_modelo()
        installed = set(
            module_model.search(
                [
                    ("name", "in", self._module_names()),
                    ("state", "=", "installed"),
                ]
            ).mapped("name")
        )
        # Los checkboxes significan «componente activo o seleccionado para instalar».
        # Antes se usaba «not in installed», que dejaba vacío el check cuando ya estaba instalado.
        deseos_por_defecto = {
            "install_busqueda_avanzada": True,
            "install_busqueda_avanzada_pos": False,
            "install_imagenes": False,
            "install_fe": True,
            "install_recepcion": True,
            "install_impresion": False,
            "install_cash_register": True,
            "install_simple_expense": True,
        }
        cash_module = self._ae360_cash_module_name()
        mapeo_campo_modulo = [
            ("install_busqueda_avanzada", "product_search_mask_base"),
            ("install_busqueda_avanzada_pos", "product_search_mask_pos"),
            ("install_imagenes", "ae360_product_image_admin"),
            ("install_fe", "ae360_fe"),
            ("install_recepcion", "ae360_fe_reception"),
            ("install_impresion", "ae360_print"),
            ("install_cash_register", cash_module),
            ("install_simple_expense", "ae360_simple_expense"),
        ]
        for campo, nombre_modulo in mapeo_campo_modulo:
            if fields_list and campo not in fields_list:
                continue
            if nombre_modulo in installed:
                values[campo] = True
            else:
                values[campo] = deseos_por_defecto[campo]
        return values

    @api.depends(
        "install_busqueda_avanzada",
        "install_busqueda_avanzada_pos",
        "install_imagenes",
        "install_fe",
        "install_recepcion",
        "install_impresion",
        "install_cash_register",
        "install_simple_expense",
    )
    def _compute_module_states(self):
        module_model = self._ae360_modulo_modelo()
        module_names = self._module_names()
        modules = {
            module.name: module.state
            for module in module_model.search([("name", "in", module_names)])
        }
        cash_module = self._ae360_cash_module_name()
        cash_installed = (
            modules.get("ae360_cash_register") == "installed"
            or modules.get("ae360_custom_payment") == "installed"
        )
        state_map = {
            "installed": "installed",
            "to install": "to_install",
            "to upgrade": "to_install",
            "to remove": "to_install",
            "uninstalled": "to_install",
        }
        for wizard in self:
            wizard.fe_state = state_map.get(modules.get("ae360_fe"), "missing")
            wizard.reception_state = state_map.get(modules.get("ae360_fe_reception"), "missing")
            wizard.busqueda_state = state_map.get(modules.get("product_search_mask_base"), "missing")
            wizard.busqueda_pos_state = state_map.get(modules.get("product_search_mask_pos"), "missing")
            wizard.imagenes_state = state_map.get(modules.get("ae360_product_image_admin"), "missing")
            wizard.estado_impresion = state_map.get(modules.get("ae360_print"), "missing")
            if cash_installed:
                wizard.cash_register_state = "installed"
            else:
                wizard.cash_register_state = state_map.get(modules.get(cash_module), "missing")
            wizard.simple_expense_state = state_map.get(
                modules.get("ae360_simple_expense"), "missing"
            )

    @api.model
    def _module_names(self):
        return [
            "product_search_mask_base",
            "product_search_mask_pos",
            "ae360_product_image_admin",
            "ae360_fe",
            "ae360_fe_reception",
            "ae360_print",
            "ae360_cash_register",
            "ae360_custom_payment",
            "ae360_simple_expense",
        ]

    def _notificacion_tras_cerrar_modal(self, titulo, mensaje):
        """Solo muestra el toast; el cierre del modal lo fuerza el boton XML con close='1'."""
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": titulo,
                "message": mensaje,
                "type": "success",
                "sticky": False,
            },
        }

    def _ae360_es_error_transitorio_bd(self, error):
        """Errores esperables bajo concurrencia (locks/serialización) que conviene reintentar."""
        tipos_transitorios = (
            psycopg2.errors.QueryCanceled,  # lock_timeout / statement_timeout
            psycopg2.errors.SerializationFailure,  # could not serialize access due to concurrent update
            psycopg2.errors.DeadlockDetected,
        )
        return isinstance(error, tipos_transitorios)

    def _ae360_instalar_con_reintentos(self, modulos_pendientes):
        """Instala módulos y reintenta si hay locks transitorios."""
        self.ensure_one()
        intentos_maximos = 5
        espera_base_segundos = 2

        for intento in range(1, intentos_maximos + 1):
            try:
                modulos_pendientes.with_context(ae360_installer_allow_modules=True).button_immediate_install()
                return
            except Exception as error:  # noqa: BLE001 (Odoo env: reintento solo en errores DB transitorios)
                # Siempre limpiar la transacción antes de reintentar o reportar.
                self.env.cr.rollback()

                if not self._ae360_es_error_transitorio_bd(error):
                    raise

                if intento >= intentos_maximos:
                    raise UserError(
                        _(
                            "La instalación chocó con bloqueos temporales de base de datos y no logró completarse.\n"
                            "Intente de nuevo en unos segundos. Si sigue ocurriendo, revise actividad concurrente o locks en PostgreSQL."
                        )
                    ) from error

                # Backoff simple: 2, 4, 8, 16...
                time.sleep(espera_base_segundos * (2 ** (intento - 1)))

    def action_install_selected(self):
        self.ensure_one()
        requested = []
        if self.install_busqueda_avanzada:
            requested.append("product_search_mask_base")
        if self.install_busqueda_avanzada_pos:
            requested.append("product_search_mask_pos")
        if self.install_imagenes:
            requested.append("ae360_product_image_admin")
        if self.install_fe:
            requested.append("ae360_fe")
        if self.install_recepcion:
            requested.append("ae360_fe_reception")
        if self.install_impresion:
            requested.append("ae360_print")
        if self.install_cash_register:
            requested.append(self._ae360_cash_module_name())
        if self.install_simple_expense:
            requested.append("ae360_simple_expense")

        expanded = set(requested)
        if "product_search_mask_pos" in expanded:
            expanded.add("product_search_mask_base")
        if "ae360_fe_reception" in expanded:
            expanded.add("ae360_fe")
        if "ae360_simple_expense" in expanded:
            expanded.add("ae360_cash_register")
            expanded.add("ae360_fe")
        requested = [name for name in self._module_names() if name in expanded]

        modulo_modelo = self._ae360_modulo_modelo()
        nombres_instalados = set(
            modulo_modelo.search(
                [
                    ("name", "in", self._module_names()),
                    ("state", "=", "installed"),
                ]
            ).mapped("name")
        )
        todo_ae360_instalado = (
            len(nombres_instalados.intersection(set(self._module_names()))) >= 8
            and (
                "ae360_cash_register" in nombres_instalados
                or "ae360_custom_payment" in nombres_instalados
            )
        )

        if not requested:
            if todo_ae360_instalado:
                return self._notificacion_tras_cerrar_modal(
                    _("AE360 ya esta instalado"),
                    _("Todos los componentes AE360 ya estan activos."),
                )
            raise UserError(_("Seleccione al menos un componente de AE360 para instalar."))

        modules = modulo_modelo.search([("name", "in", requested)])
        found = set(modules.mapped("name"))
        missing = [name for name in requested if name not in found]
        if missing:
            raise UserError(
                _("No se encontraron estos modulos en Apps: %s")
                % ", ".join(missing)
            )

        pending = modules.filtered(lambda module: module.state != "installed")
        if not pending:
            return self._notificacion_tras_cerrar_modal(
                _("AE360 ya esta instalado"),
                _("Los componentes seleccionados ya estaban instalados."),
            )

        self._ae360_instalar_con_reintentos(pending)
        auto_notes = []
        if self.install_busqueda_avanzada_pos:
            auto_notes.append(_("Búsqueda Avanzada en POS instala Búsqueda Avanzada automáticamente."))
        if self.install_recepcion:
            auto_notes.append(_("Recepción instala Facturación Electrónica automáticamente."))
        if self.install_simple_expense:
            auto_notes.append(
                _("Gastos y cierre instala Cajas AE360 y Facturación Electrónica automáticamente.")
            )
        message = _("Los modulos seleccionados se instalaron correctamente.")
        if auto_notes:
            message = "%s\n\n%s" % (message, "\n".join(auto_notes))
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Instalacion AE360 completada"),
                "message": message,
                "type": "success",
                "sticky": False,
                "next": {"type": "ir.actions.client", "tag": "reload"},
            },
        }
