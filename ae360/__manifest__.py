# -*- coding: utf-8 -*-
{
    "name": "AE360",
    "summary": "AE360: instalador de componentes y panel de configuración",
    "description": """
        Instalador inicial AE360 para seleccionar qué componentes desea activar
        en una base de Odoo.

        Componentes disponibles:
        - AE360 - Búsqueda Avanzada (Paticas)
        - AE360 - Administrador de Imágenes
        - AE360 - Impresión
        - AE360 - Facturación Electrónica Costa Rica
        - AE360 - Recepción de Comprobantes Costa Rica
        - AE360 - Licenciamiento
    """,
    "author": "AE360",
    "website": "https://www.ae360.pro",
    "category": "Productivity",
    "version": "20.0.1.0.17",
    "license": "LGPL-3",
    "depends": [
        "base",
        "web",
        "account",
    ],
    "data": [
        "security/ir.access.csv",
        "views/ae360_installer_views.xml",
        "views/ae360_dashboard_views.xml",
        "views/res_config_settings_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "ae360/static/src/ae360_dashboard/ae360_dashboard.js",
            "ae360/static/src/ae360_dashboard/ae360_dashboard.xml",
            "ae360/static/src/ae360_dashboard/ae360_dashboard.css",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
}
