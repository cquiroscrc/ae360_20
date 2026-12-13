# -*- coding: utf-8 -*-
{
    "name": "AE360 License Server",
    "summary": "Servidor basico para emitir y renovar licencias AE360",
    "author": "AE360",
    "website": "https://ae360.pro",
    "category": "Hidden",
    "version": "19.0.1.0.1",
    "license": "LGPL-3",
    "depends": [
        "ae360",
        "base_setup",
    ],
    "external_dependencies": {
        "python": ["cryptography"],
    },
    "data": [
        "security/ir.model.access.csv",
        "views/ae360_license_server_views.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}
