# -*- coding: utf-8 -*-
from odoo import models


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    def session_info(self):
        resultado = super().session_info()
        try:
            if resultado.get("is_internal_user"):
                estado = self.env["ae360.fe.catalogos.estado"]
                resultado["ae360_fe_catalogos_bloqueado"] = bool(
                    estado.interfaz_fe_catalogos_bloqueada()
                )
        except Exception:  # noqa: BLE001
            resultado["ae360_fe_catalogos_bloqueado"] = False
        return resultado
