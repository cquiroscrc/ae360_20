# -*- coding: utf-8 -*-
"""
Extensión de fetchmail.server para detectar y procesar
adjuntos XML de comprobantes electrónicos CR en el correo entrante.

Cuando Odoo recibe un correo en la cuenta configurada:
  1. Revisa si hay adjuntos con extensión .xml
  2. Intenta parsear cada XML como comprobante CR v4.4
  3. Si es válido, crea un registro fe.reception

Configuración en Odoo:
  Ajustes → Discusión → Servidores de correo entrante
  Agregar cuenta IMAP con el alias de facturas (ej: facturas@empresa.cr)
"""

import logging

from odoo import models

_log = logging.getLogger(__name__)


class FetchmailServer(models.Model):
    _inherit = "fetchmail.server"

    def _process_received_message(self, msg):
        """
        Override del procesamiento de correo de Odoo.
        Si el correo contiene adjuntos XML de FE, los procesa.
        El correo sigue su flujo normal después.
        """
        # Detectar adjuntos XML de FE en el mensaje
        for part in msg.walk():
            content_type = part.get_content_type()
            filename = part.get_filename() or ""

            if content_type == "text/xml" or filename.lower().endswith(".xml"):
                xml_bytes = part.get_payload(decode=True)
                if xml_bytes:
                    self._try_procesar_fe_xml(xml_bytes, filename)

        return super()._process_received_message(msg)

    def _try_procesar_fe_xml(self, xml_bytes: bytes, filename: str) -> None:
        """
        Intenta procesar un XML como comprobante FE CR.
        Ignora silenciosamente si no es un XML de FE válido.
        """
        try:
            from odoo.addons.ae360_fe.cr_fe_services import XMLParser
            parser = XMLParser()
            doc = parser.parsear(xml_bytes)

            # Verificar que sea un comprobante CR (tiene clave de 50 dígitos)
            if not doc.clave or len(doc.clave) != 50 or not doc.clave.isdigit():
                return  # No es un XML de FE CR, ignorar

            _log.info("XML de FE detectado en correo: clave %s", doc.clave)

            self.env["fe.reception"].sudo().crear_desde_xml(xml_bytes, canal="correo")

        except Exception as exc:
            _log.warning(
                "No se pudo procesar adjunto XML '%s' como FE: %s", filename, exc
            )
