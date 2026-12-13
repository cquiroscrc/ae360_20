# -*- coding: utf-8 -*-
"""Correspondencia ATV CIIU3 ↔ TRIBU-CR CIIU4 (PDF oficial Hacienda)."""

from __future__ import annotations

import hashlib
import logging
import re
import urllib.error
import urllib.request
from datetime import datetime
import io

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

URL_CIIU_HACIENDA_DEFECTO = (
    "https://www.hacienda.go.cr/docs/CorrespondenciaATVCIIU3-TRIBUCRCIIU4-Completo.pdf"
)


def normalizar_codigo_ciiu4(codigo_subclase_tribu: str) -> str:
    """Convierte subclase TRIBU-CR (p. ej. 0114.0) a 6 dígitos para el XML FE."""
    solo_digitos = re.sub(r"[^0-9]", "", (codigo_subclase_tribu or "").strip())
    if not solo_digitos:
        return ""
    if len(solo_digitos) > 6:
        solo_digitos = solo_digitos[:6]
    return solo_digitos.zfill(6)


def _es_fila_encabezado_o_vacia(primera_celda: str) -> bool:
    texto = (primera_celda or "").strip().lower()
    if not texto:
        return True
    if "versión" in texto or "version" in texto:
        return True
    if "código" in texto or "codigo" in texto:
        return True
    return False


class L10nCrCiiuCorrespondencia(models.Model):
    _name = "l10n_cr.ciiu.correspondencia"
    _description = "Correspondencia CIIU3 ATV / CIIU4 TRIBU-CR"
    _order = "codigo_subclase_tribu, codigo_atv"
    _rec_name = "name"
    _rec_names_search = [
        "codigo_atv",
        "codigo_ciiu4",
        "codigo_subclase_tribu",
        "nombre_atv",
        "nombre_subclase_tribu",
        "name",
    ]

    active = fields.Boolean(string="Activo", default=True)
    name = fields.Char(string="Nombre", compute="_compute_name", store=True)

    codigo_atv = fields.Char(
        string="Código actividad ATV (CIIU3)",
        required=True,
        index=True,
        help="Código de actividad registrada en ATV (versión CIIU 3).",
    )
    nombre_atv = fields.Char(
        string="Nombre actividad ATV",
        required=True,
    )
    codigo_subclase_tribu = fields.Char(
        string="Código subclase TRIBU-CR",
        required=True,
        index=True,
        help="Subclase según TRIBU-CR (CIIU 4), tal como en el PDF de Hacienda.",
    )
    nombre_subclase_tribu = fields.Char(
        string="Nombre subclase TRIBU-CR",
        required=True,
    )
    especialidad_tribu = fields.Char(
        string="Especialidad TRIBU-CR",
    )
    codigo_ciiu4 = fields.Char(
        string="Código CIIU 4 (6 dígitos FE)",
        required=True,
        index=True,
        help="Referencia numérica CIIU4 (6 dígitos). En el XML FE se usa codigo_subclase_tribu (p. ej. 4530.0).",
    )

    source_url = fields.Char(string="Fuente", readonly=True)
    source_hash = fields.Char(string="SHA256 fuente", readonly=True)
    source_fetched_at = fields.Datetime(string="Sincronizado el", readonly=True)

    _sql_constraints = [
        (
            "l10n_cr_ciiu_correspondencia_codigo_atv_unico",
            "unique(codigo_atv)",
            "El código de actividad ATV debe ser único en el catálogo.",
        ),
    ]

    @api.depends(
        "codigo_subclase_tribu",
        "nombre_subclase_tribu",
        "codigo_atv",
        "nombre_atv",
        "codigo_ciiu4",
    )
    def _compute_name(self):
        for registro in self:
            registro.name = registro._etiqueta_actividad_ciiu()

    @api.depends(
        "codigo_subclase_tribu",
        "nombre_subclase_tribu",
        "codigo_atv",
        "nombre_atv",
        "codigo_ciiu4",
    )
    def _compute_display_name(self):
        for registro in self:
            registro.display_name = registro._etiqueta_actividad_ciiu()

    def _etiqueta_actividad_ciiu(self):
        """Etiqueta unificada: CIIU3 (ATV), CIIU4 (TRIBU) y descripción."""
        self.ensure_one()
        ciiu3 = (self.codigo_atv or "").strip()
        subclase = (self.codigo_subclase_tribu or "").strip()
        ciiu4_num = (self.codigo_ciiu4 or "").strip()
        nombre = (self.nombre_subclase_tribu or self.nombre_atv or "").strip()
        codigos = []
        if ciiu3:
            codigos.append(f"CIIU3 {ciiu3}")
        if subclase:
            codigos.append(f"CIIU4 {subclase}")
        elif ciiu4_num:
            codigos.append(f"CIIU4 {ciiu4_num}")
        prefijo = " · ".join(codigos)
        if nombre:
            return f"{prefijo} — {nombre}"[:200] if prefijo else nombre[:200]
        return prefijo[:200]

    def action_sincronizar_desde_hacienda(self):
        if not (
            self.env.user.has_group("base.group_system")
            or self.env.user.has_group("account.group_account_manager")
        ):
            raise UserError(
                _("Solo administradores o responsables de contabilidad pueden sincronizar CIIU.")
            )
        return self.sudo()._importar_desde_pdf_hacienda()

    @api.model
    def _importar_desde_pdf_hacienda(self):
        try:
            import pdfplumber
        except ImportError as exc:
            raise UserError(
                _(
                    "Instale la librería Python «pdfplumber» en el entorno de Odoo "
                    "(dependencia del módulo ae360_fe)."
                )
            ) from exc

        icp = self.env["ir.config_parameter"].sudo()
        url = (icp.get_param("ae360_fe.ciiu_correspondencia_url") or "").strip() or URL_CIIU_HACIENDA_DEFECTO

        solicitud = urllib.request.Request(
            url,
            headers={
                "User-Agent": "AE360-FE-Odoo/1.0 (sincronización CIIU Hacienda CR; +https://ae360.pro)"
            },
        )
        try:
            with urllib.request.urlopen(solicitud, timeout=300) as respuesta:
                contenido = respuesta.read()
        except urllib.error.HTTPError as exc:
            raise UserError(
                _("No se pudo descargar el PDF (HTTP %(code)s). URL: %(url)s")
                % {"code": exc.code, "url": url}
            ) from exc
        except urllib.error.URLError as exc:
            raise UserError(
                _("No se pudo descargar el PDF de correspondencia CIIU.\n\n%(err)s")
                % {"err": exc.reason or str(exc)}
            ) from exc

        return self._importar_desde_contenido_pdf(contenido, url)

    @api.model
    def _importar_desde_contenido_pdf(self, contenido_pdf: bytes, url: str):
        import pdfplumber

        hash_fuente = hashlib.sha256(contenido_pdf).hexdigest()
        ahora = fields.Datetime.now()
        filas_parseadas: list[dict] = []

        with pdfplumber.open(io.BytesIO(contenido_pdf)) as documento:
            for pagina in documento.pages:
                tablas = pagina.extract_tables() or []
                if not tablas:
                    continue
                tabla = tablas[0]
                for fila in tabla:
                    if not fila or len(fila) < 5:
                        continue
                    celdas = [(str(c).strip() if c is not None else "") for c in fila[:5]]
                    if _es_fila_encabezado_o_vacia(celdas[0]):
                        continue
                    if not celdas[0].isdigit():
                        continue
                    codigo_subclase = celdas[2]
                    codigo_ciiu4 = normalizar_codigo_ciiu4(codigo_subclase)
                    if len(codigo_ciiu4) != 6:
                        continue
                    filas_parseadas.append(
                        {
                            "codigo_atv": celdas[0],
                            "nombre_atv": celdas[1][:500],
                            "codigo_subclase_tribu": codigo_subclase[:32],
                            "nombre_subclase_tribu": celdas[3][:500],
                            "especialidad_tribu": (celdas[4] or "N/A")[:250],
                            "codigo_ciiu4": codigo_ciiu4,
                        }
                    )

        if not filas_parseadas:
            raise UserError(
                _("No se extrajeron filas del PDF. Compruebe el formato del archivo en Hacienda.")
            )

        existentes = {
            r.codigo_atv: r
            for r in self.with_context(active_test=False).search([])
        }
        creados = 0
        actualizados = 0
        for datos in filas_parseadas:
            valores = {
                **datos,
                "active": True,
                "source_url": url,
                "source_hash": hash_fuente,
                "source_fetched_at": ahora,
            }
            registro = existentes.get(datos["codigo_atv"])
            if registro:
                registro.write(valores)
                actualizados += 1
            else:
                self.create(valores)
                creados += 1

        icp = self.env["ir.config_parameter"].sudo()
        icp.set_param("ae360_fe.ciiu_ultima_sincronizacion", fields.Datetime.to_string(ahora))

        mensaje = _(
            "Correspondencia CIIU: %(total)s filas en PDF, %(nuevos)s nuevas, %(act)s actualizadas."
        ) % {
            "total": len(filas_parseadas),
            "nuevos": creados,
            "act": actualizados,
        }
        _logger.info("ae360_fe: %s", mensaje)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Catálogo CIIU Hacienda"),
                "message": mensaje,
                "type": "success",
                "sticky": False,
            },
        }
