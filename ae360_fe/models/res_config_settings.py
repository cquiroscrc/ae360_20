# -*- coding: utf-8 -*-
"""
Parámetros globales FE en ``res.config.settings`` (solo claves ``ir.config_parameter``).

La configuración por compañía (ATV, certificado, sucursal/terminal, etc.) se edita en
la app «AE360 FE» (panel, pestaña «Emisor»).
"""

from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    ae360_fe_cabys_source_url = fields.Char(
        string="URL catálogo CABYS (BCCR)",
        config_parameter="ae360_fe.cabys_source_url",
        help="URL del XLSX oficial del BCCR. Si Hacienda o el BCCR cambian la ruta, actualícela aquí.",
    )
    ae360_fe_ubicacion_cr_codificacion_url = fields.Char(
        string="URL archivo codificación ubicación CR (Hacienda)",
        config_parameter="ae360_fe.ubicacion_cr_codificacion_url",
        help=(
            "URL del XLSX oficial de codificación territorial de Ministerio de Hacienda "
            "(provincia, cantón, distrito, barrio con nombre). "
            "Ejemplo: https://www.hacienda.go.cr/docs/Codificacionubicacion_V4.4.xlsx . "
            "La sincronización automática del módulo usa hoy una API JSON pública solo para "
            "provincia/cantón/distrito; este enlace queda como referencia y para futuras "
            "versiones que importen directamente el Excel."
        ),
    )
    ae360_fe_ubicacion_cr_sync_timeout = fields.Integer(
        string="Timeout descarga ubicaciones (segundos)",
        config_parameter="ae360_fe.ubicacion_cr_sync_timeout",
        default=120,
    )
    ae360_fe_ciiu_correspondencia_url = fields.Char(
        string="URL correspondencia CIIU (Hacienda)",
        config_parameter="ae360_fe.ciiu_correspondencia_url",
        help="PDF oficial CorrespondenciaATVCIIU3-TRIBUCRCIIU4-Completo.pdf",
    )
    ae360_fe_ubicacion_cr_sync_enabled = fields.Boolean(
        string="Sincronización automática de ubicaciones CR (cron)",
        config_parameter="ae360_fe.ubicacion_cr_sync_enabled",
        default=True,
        help="Si está desactivado, el cron semanal no descargará el archivo de Hacienda.",
    )
