# -*- coding: utf-8 -*-
"""Wizard de carga manual de XML de comprobantes recibidos."""

import base64
import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_log = logging.getLogger(__name__)


class FeReceptionUploadWizard(models.TransientModel):
    """
    Wizard para cargar uno o varios archivos XML de comprobantes electrónicos
    de forma manual.

    Acepta archivos .xml individuales o un .zip con múltiples XMLs.
    """
    _name = "fe.reception.upload.wizard"
    _description = "Subir XML de comprobantes recibidos"

    xml_file = fields.Binary(
        string="Archivo XML",
        required=True,
        help="Seleccione el archivo XML del comprobante electrónico recibido.",
    )
    xml_fname = fields.Char(string="Nombre del archivo")
    resultado = fields.Text(string="Resultado", readonly=True)

    def action_procesar(self):
        """Procesa el XML cargado y crea el registro de recepción."""
        self.ensure_one()
        if not self.xml_file:
            raise UserError(_("Seleccione un archivo XML antes de continuar."))

        fname = (self.xml_fname or "").lower()

        if fname.endswith(".zip"):
            return self._procesar_zip()
        else:
            return self._procesar_xml_single(base64.b64decode(self.xml_file))

    def _procesar_xml_single(self, xml_bytes: bytes):
        try:
            rec = self.env["fe.reception"].crear_desde_xml(xml_bytes, canal="manual")
            return {
                "type": "ir.actions.act_window",
                "res_model": "fe.reception",
                "res_id": rec.id,
                "view_mode": "form",
                "target": "current",
            }
        except Exception as exc:
            raise UserError(_("Error al procesar el XML: %s") % str(exc)) from exc

    def _procesar_zip(self):
        import zipfile
        import io
        resultados = []
        zip_bytes = base64.b64decode(self.xml_file)
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            for name in zf.namelist():
                if name.lower().endswith(".xml"):
                    try:
                        xml_bytes = zf.read(name)
                        self.env["fe.reception"].crear_desde_xml(xml_bytes, canal="manual")
                        resultados.append(f"✅ {name}")
                    except Exception as exc:
                        resultados.append(f"❌ {name}: {exc}")

        self.resultado = "\n".join(resultados)
        return {"type": "ir.actions.act_window_close"}
