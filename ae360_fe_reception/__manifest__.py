# -*- coding: utf-8 -*-
{
    "name": "AE360-Recepción de Comprobantes Costa Rica",
    "summary": "Recibe, acepta y rechaza facturas de proveedores (Hacienda v4.4)",
    "description": """
        Módulo complementario para la recepción de comprobantes electrónicos CR.

        Funcionalidades:
        - Sincronización automática del resumen oficial de comprobantes en Hacienda
        - Lectura de correo IMAP con adjuntos XML usando Discuss / mail gateway
        - Carga manual de archivos XML
        - Parser de XML v4.4 con enriquecimiento del registro y creación automática
          de facturas de proveedor en borrador cuando el XML está disponible
        - Panel de recepción con estado de cada documento y días para responder
        - Aceptación / rechazo individual o masivo
        - Envío automático del MensajeReceptor a Hacienda
        - Alerta automática cuando un documento está próximo a vencer (8 días)
        - Auto-respuesta configurable por compañía, proveedor y monto
    """,
    "author": "AE360",
    "website": "https://ae360.pro",
    "category": "Hidden",
    "version": "20.0.1.0.7",
    "license": "OPL-1",
    "depends": [
        "ae360",
        "ae360_fe",
        "account",
        "mail",
    ],
    "data": [
        "security/ir.access.csv",
        "data/reception_cron.xml",
        "views/res_partner_views.xml",
        "views/fe_reception_views.xml",
        "wizard/reception_upload_views.xml",
        "views/menu_views.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}
