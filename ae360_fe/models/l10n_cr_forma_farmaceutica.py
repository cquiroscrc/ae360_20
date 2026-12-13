# -*- coding: utf-8 -*-
"""Catálogo de formas farmacéuticas según Nota 9 / Nota 19 Hacienda CR (V4.4)."""

import io
import logging
import urllib.error
import urllib.request

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

try:
    from openpyxl import load_workbook
except ImportError:  # pragma: no cover
    load_workbook = None

URL_FORMA_FARMACEUTICA_DEFECTO = (
    "https://www.hacienda.go.cr/docs/Nota_9_Codigo_Forma_Farmaceutica.xlsx"
)
AGENTE = "AE360-FE-Odoo/1.0 (sincronización forma farmacéutica; +https://ae360.pro)"


def _texto_celda(valor):
    if valor is None:
        return ""
    return str(valor).strip()


class L10nCrFormaFarmaceutica(models.Model):
    _name = "l10n_cr.forma.farmaceutica"
    _description = "Forma Farmacéutica (Hacienda CR)"
    _order = "codigo"
    _rec_name = "descripcion"

    codigo = fields.Char(
        string="Código",
        required=True,
        index=True,
        help="Código oficial según catálogo 'Código de forma Farmacéutica' de Hacienda CR.",
    )
    descripcion = fields.Char(
        string="Descripción",
        required=True,
        translate=False,
    )
    activo = fields.Boolean(default=True)

    def name_get(self):
        return [(rec.id, f"{rec.codigo} – {rec.descripcion}") for rec in self]

    @api.model
    def _puede_sincronizar_catalogo(self):
        usuario = self.env.user
        return usuario.has_group("base.group_system") or usuario.has_group(
            "account.group_account_manager"
        )

    @api.model
    def action_sincronizar_desde_hacienda(self):
        """Importa o actualiza desde el Excel oficial (Nota 9)."""
        if not self._puede_sincronizar_catalogo():
            raise UserError(_("Solo administradores o responsables de contabilidad pueden sincronizar este catálogo."))
        if load_workbook is None:
            raise UserError(
                _(
                    "Instale la librería openpyxl en el entorno Python del servidor "
                    "(declarada en external_dependencies del módulo ae360_fe)."
                )
            )
        icp = self.env["ir.config_parameter"].sudo()
        url = (icp.get_param("ae360_fe.forma_farmaceutica_xlsx_url") or "").strip() or URL_FORMA_FARMACEUTICA_DEFECTO
        solicitud = urllib.request.Request(url, headers={"User-Agent": AGENTE})
        try:
            with urllib.request.urlopen(solicitud, timeout=120) as respuesta:
                contenido = respuesta.read()
        except urllib.error.HTTPError as exc:
            raise UserError(
                _("No se pudo descargar el catálogo (HTTP %(code)s). URL: %(url)s")
                % {"code": exc.code, "url": url}
            ) from exc
        except urllib.error.URLError as exc:
            raise UserError(
                _("No se pudo descargar el Excel de formas farmacéuticas.\n\n%(err)s")
                % {"err": exc.reason or str(exc)}
            ) from exc

        return self.importar_formas_farmaceuticas_desde_bytes_xlsx(contenido, url)

    @api.model
    def importar_formas_farmaceuticas_desde_bytes_xlsx(self, contenido: bytes, etiqueta_fuente=None):
        """Importa o actualiza formas farmacéuticas desde bytes XLSX (descarga o archivo subido)."""
        if load_workbook is None:
            raise UserError(
                _(
                    "Instale la librería openpyxl en el entorno Python del servidor "
                    "(declarada en external_dependencies del módulo ae360_fe)."
                )
            )
        etiqueta = etiqueta_fuente or _("archivo importado")
        libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
        try:
            hoja = libro[libro.sheetnames[0]]
            filas = list(hoja.iter_rows(values_only=True))
        finally:
            libro.close()

        if not filas:
            raise UserError(_("El archivo Excel no contiene filas."))

        encabezado = [_texto_celda(c).lower() for c in filas[0]]
        indice_codigo = None
        indice_descripcion = None
        for indice, texto in enumerate(encabezado):
            if "codigo" in texto or "código" in texto:
                indice_codigo = indice
            if "descripcion" in texto or "descripción" in texto or "forma" in texto:
                indice_descripcion = indice
        fila_inicio = 1
        if indice_codigo is None or indice_descripcion is None:
            indice_codigo, indice_descripcion = 0, 1
            fila_inicio = 0

        creados = 0
        actualizados = 0
        for fila in filas[fila_inicio:]:
            if not fila or not any(fila):
                continue
            codigo = _texto_celda(fila[indice_codigo] if indice_codigo < len(fila) else "")
            if not codigo:
                continue
            desc_raw = fila[indice_descripcion] if indice_descripcion < len(fila) else ""
            descripcion = _texto_celda(desc_raw) or codigo
            existente = self.search([("codigo", "=", codigo)], limit=1)
            if existente:
                if existente.descripcion != descripcion or not existente.activo:
                    existente.write({"descripcion": descripcion, "activo": True})
                    actualizados += 1
            else:
                self.create({"codigo": codigo, "descripcion": descripcion, "activo": True})
                creados += 1

        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param(
            "ae360_fe.forma_farmaceutica_ultima_sincronizacion",
            fields.Datetime.now().isoformat(),
        )
        _logger.info(
            "Formas farmacéuticas: sincronización desde %s — creados=%s actualizados=%s",
            etiqueta,
            creados,
            actualizados,
        )
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Formas farmacéuticas"),
                "message": _("Creados: %(c)s — Actualizados: %(a)s") % {"c": creados, "a": actualizados},
                "type": "success",
                "sticky": False,
            },
        }
