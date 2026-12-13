# -*- coding: utf-8 -*-
import logging
import time

from odoo import _, api, models
from odoo.addons.base.models.ir_module import assert_log_admin_access
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class IrModuleModule(models.Model):
    _inherit = "ir.module.module"

    def _ae360_no_desinstalable(self):
        """Módulos que no deben desinstalarse (política de servidor)."""
        return {"ae360_kernel"}

    def _ae360_modulos_protegidos(self):
        """Módulos internos AE360 que no deben manejarse desde Apps.

        Esta política debe aplicar incluso si el módulo `ae360` (producto visible)
        está desinstalado; por eso vive en `ae360_kernel` y se carga como
        `server_wide_modules`.
        """
        return {
            "product_search_mask_base",
            "product_search_mask_pos",
            "ae360_product_image_admin",
            "ae360_fe",
            "ae360_fe_pos",
            "ae360_fe_reception",
            "ae360_license",
            "ae360_license_server",
            "ae360_print",
            "ae360_cash_register",
            "ae360_custom_payment",
        }

    def _ae360_contexto_permita_modulos_protegidos(self):
        return bool(self.env.context.get("ae360_installer_allow_modules"))

    def _ae360_contexto_sin_filtro_modulos_protegidos(self):
        """Operaciones internas (p.ej. `update_list`) deben ver el universo completo de módulos."""
        return bool(self.env.context.get("ae360_kernel_sin_filtro_modulos_protegidos"))

    def _ae360_dominio_solicita_modulo_protegido_por_nombre(self, domain):
        """Si el dominio pide un módulo protegido por nombre, no aplicar el filtro de exclusión.

        Sin esto, una búsqueda ``[('name', '=', 'ae360_fe')]`` se combina con
        ``('name', 'not in', ..., 'ae360_fe')`` y queda insatisfactible: Odoo
        interpreta que la dependencia no existe al actualizar otros módulos.
        """
        if not domain:
            return False
        protegidos = self._ae360_modulos_protegidos()
        for elemento in domain:
            if elemento in ("|", "&", "!"):
                continue
            if not isinstance(elemento, (list, tuple)) or len(elemento) != 3:
                continue
            campo, operador, valor = elemento
            if campo != "name":
                continue
            if operador == "=" and valor in protegidos:
                return True
            if operador == "in" and isinstance(valor, (list, tuple)) and set(valor) & protegidos:
                return True
        return False

    def _ae360_ocultar_componentes_en_apps(self, domain, active_test=True):
        if self._ae360_contexto_permita_modulos_protegidos():
            return domain
        if self._ae360_contexto_sin_filtro_modulos_protegidos():
            return domain
        if self._ae360_dominio_solicita_modulo_protegido_por_nombre(domain):
            return domain
        # ``Model.fetch()`` resuelve lecturas con ``_search([('id','in', ids)], active_test=False)``.
        # Si aquí seguimos filtrando por nombre, esos ids desaparecen del query y Odoo cree que no hay
        # acceso de lectura (AccessError / "top-secret") aunque el usuario sea OdooBot.
        if not active_test:
            return domain
        return list(domain or []) + [("name", "not in", list(self._ae360_modulos_protegidos()))]

    @assert_log_admin_access
    @api.model
    def update_list(self):
        # `update_list()` hace `search([])` para reconciliar addons vs DB. Si filtramos módulos
        # protegidos en `_search`, Odoo cree que no existen e intenta crearlos otra vez.
        return super(
            IrModuleModule,
            self.with_context(ae360_kernel_sin_filtro_modulos_protegidos=True),
        ).update_list()

    @api.model
    def _search(
        self,
        domain,
        offset=0,
        limit=None,
        order=None,
        *,
        active_test=True,
        bypass_access=False,
    ):
        domain = self._ae360_ocultar_componentes_en_apps(domain, active_test=active_test)
        return super()._search(
            domain,
            offset=offset,
            limit=limit,
            order=order,
            active_test=active_test,
            bypass_access=bypass_access,
        )

    @api.model
    def web_search_read(self, domain, specification, offset=0, limit=None, order=None, count_limit=None):
        domain = self._ae360_ocultar_componentes_en_apps(domain)
        return super().web_search_read(
            domain, specification, offset=offset, limit=limit, order=order, count_limit=count_limit
        )

    def _ae360_validar_operacion_modulos(self):
        if self._ae360_contexto_permita_modulos_protegidos():
            return
        protegidos = self._ae360_modulos_protegidos()
        afectados = [m.name for m in self if m.name in protegidos]
        if afectados:
            raise UserError(
                _(
                    "Este componente AE360 no debe manejarse directamente desde Apps.\n\n"
                    "Use el asistente AE360 (Ajustes → AE360) para seleccionar los componentes."
                )
            )

    def button_immediate_install(self):
        self._ae360_validar_operacion_modulos()
        return super().button_immediate_install()

    def button_immediate_upgrade(self):
        self._ae360_validar_operacion_modulos()
        nombres = ", ".join(self.mapped("name"))
        inicio = time.perf_counter()
        _logger.warning("AE360 Kernel: inicio de actualización inmediata de módulos: %s", nombres)
        try:
            return super().button_immediate_upgrade()
        finally:
            _logger.warning(
                "AE360 Kernel: fin de actualización inmediata (%s) en %.1f s",
                nombres,
                time.perf_counter() - inicio,
            )

    def _ae360_validar_no_desinstalar_kernel(self):
        if self._ae360_contexto_permita_modulos_protegidos():
            return
        no_desinstalables = self._ae360_no_desinstalable()
        if any(modulo.name in no_desinstalables for modulo in self):
            raise UserError(
                _(
                    "No puede desinstalar AE360 Kernel.\n\n"
                    "Este módulo aplica políticas de seguridad/visibilidad necesarias para AE360.\n"
                    "Si requiere deshabilitar estas políticas, debe hacerse a nivel de servidor."
                )
            )

    def button_immediate_uninstall(self):
        self._ae360_validar_no_desinstalar_kernel()
        return super().button_immediate_uninstall()

    def button_uninstall(self):
        self._ae360_validar_no_desinstalar_kernel()
        return super().button_uninstall()

    def button_uninstall_wizard(self):
        self._ae360_validar_no_desinstalar_kernel()
        return super().button_uninstall_wizard()

