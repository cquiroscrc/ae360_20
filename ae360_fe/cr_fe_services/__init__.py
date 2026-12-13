# -*- coding: utf-8 -*-
"""Librería mínima FE Costa Rica (v4.4): clave/consecutivo, XML, firma y API Hacienda.

Subdirectories
--------------
- validation/  — Hacienda v4.4 rule validators and catalog constants
- emission/    — Invoice XML building, signing, and queue tracking
- hacienda/    — API client and auto-response evaluation
- xml_core/    — Generic XML builder, parser, signer, key generator
- xsd/         — XSD schema sync, paths, and validation
- utils/       — Decimal formatting and shared helpers
"""

from .hacienda.auto_response import evaluar_respuesta_automatica
from .validation._base_validacion_hacienda_cr import ErrorValidacionReglasHacienda
from .utils.decimal_hacienda_cr import formato_monto_xml_cr
from .hacienda.hacienda_client import HaciendaClient
from .xml_core.key_generator import KeyGenerator
from .validation.contexto_validacion_fe_v44 import ContextoValidacionFeV44
from .validation.validador_comprobante_v44 import aplicar_todas_validaciones_hacienda_v44
from .xml_core.xml_builder import XMLBuilder
from .xml_core.xml_parser import XMLParser
from .xml_core.xml_signer import XMLSigner

__all__ = [
    "aplicar_todas_validaciones_hacienda_v44",
    "ContextoValidacionFeV44",
    "evaluar_respuesta_automatica",
    "ErrorValidacionReglasHacienda",
    "formato_monto_xml_cr",
    "HaciendaClient",
    "KeyGenerator",
    "XMLBuilder",
    "XMLParser",
    "XMLSigner",
]
