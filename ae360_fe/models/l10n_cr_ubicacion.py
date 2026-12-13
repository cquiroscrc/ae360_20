# -*- coding: utf-8 -*-
"""Catálogo territorial CR (provincia → cantón → distrito → barrio) para vistas FE.

La sincronización lee el **XLSX oficial** de codificación territorial publicado por
Ministerio de Hacienda (por defecto «Codificacionubicacion_V4.4.xlsx»). La URL y el
timeout se configuran en el panel AE360 FE (administración) o en ``ir.config_parameter``
(`ae360_fe.ubicacion_cr_codificacion_url`).
"""

import io
import logging
import urllib.error
import urllib.request

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

URL_DEFECTO_CODIFICACION_UBICACION_CR = (
    "https://www.hacienda.go.cr/docs/Codificacionubicacion_V4.4.xlsx"
)


def _descargar_bytes_codificacion_ubicacion_cr(url, tiempo_espera):
    """Descarga el archivo Excel. Hacienda (Akamai) suele exigir Accept típico de navegador."""
    solicitud = urllib.request.Request(
        url.strip(),
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; AE360-FE-Odoo/1.0; +https://ae360.pro)",
            "Accept": (
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,"
                "application/octet-stream,*/*"
            ),
            "Accept-Language": "es-CR,es;q=0.9",
        },
    )
    with urllib.request.urlopen(solicitud, timeout=tiempo_espera) as respuesta:
        return respuesta.read()


def _entero_codigo_ubicacion(valor):
    if valor is None:
        return None
    if isinstance(valor, str) and not str(valor).strip():
        return None
    try:
        return int(float(valor))
    except (TypeError, ValueError):
        return None


def _texto_nombre_ubicacion(valor):
    if valor is None:
        return ""
    return str(valor).strip()


def codigo_xml_provincia_cr(valor, defecto="1"):
    """Provincia en XML Hacienda v4.4: 1 dígito (1–7).

    El catálogo interno guarda ``cod_prov`` con 2 dígitos (p. ej. ``01``).
    """
    texto = str(valor if valor is not None else defecto).strip() or defecto
    if not texto.isdigit():
        return defecto
    if len(texto) >= 2:
        return str(int(texto[:2]))
    return str(int(texto))


def codigo_xml_canton_cr(valor, defecto="01"):
    """Cantón en XML Hacienda v4.4: 2 dígitos dentro de la provincia.

    El catálogo guarda ``cod_canton`` como provincia+cantón (4 dígitos, p. ej. ``0101``).
    """
    texto = str(valor if valor is not None else defecto).strip() or defecto
    if not texto.isdigit():
        return defecto
    if len(texto) <= 2:
        return f"{int(texto):02d}"
    if len(texto) == 4:
        return f"{int(texto[2:4]):02d}"
    if len(texto) >= 6:
        return f"{int(texto[2:4]):02d}"
    return f"{int(texto[-2:]):02d}"


def codigo_xml_distrito_cr(valor, defecto="01"):
    """Distrito en XML Hacienda v4.4: 2 dígitos dentro del cantón.

    El catálogo guarda ``cod_distrito`` con 6 dígitos (p. ej. ``010101``).
    """
    texto = str(valor if valor is not None else defecto).strip() or defecto
    if not texto.isdigit():
        return defecto
    if len(texto) <= 2:
        return f"{int(texto):02d}"
    if len(texto) >= 6:
        return f"{int(texto[4:6]):02d}"
    if len(texto) == 4:
        return f"{int(texto[2:4]):02d}"
    return f"{int(texto[-2:]):02d}"


class L10nCrUbicacionProvincia(models.Model):
    _name = "l10n_cr.ubicacion.provincia"
    _description = "Provincia Costa Rica (catálogo FE)"
    _rec_name = "nombre"

    codigo = fields.Char(string="Código", required=True, index=True)
    nombre = fields.Char(string="Nombre", required=True)


class L10nCrUbicacionCanton(models.Model):
    _name = "l10n_cr.ubicacion.canton"
    _description = "Cantón Costa Rica (catálogo FE)"
    _rec_name = "nombre"

    codigo = fields.Char(string="Código", required=True, index=True)
    nombre = fields.Char(string="Nombre", required=True)
    provincia_id = fields.Many2one(
        "l10n_cr.ubicacion.provincia",
        string="Provincia",
        required=True,
        ondelete="cascade",
    )


class L10nCrUbicacionDistrito(models.Model):
    _name = "l10n_cr.ubicacion.distrito"
    _description = "Distrito Costa Rica (catálogo FE)"
    _rec_name = "nombre"

    codigo = fields.Char(string="Código", required=True, index=True)
    nombre = fields.Char(string="Nombre", required=True)
    canton_id = fields.Many2one(
        "l10n_cr.ubicacion.canton",
        string="Cantón",
        required=True,
        ondelete="cascade",
    )


class L10nCrUbicacionBarrio(models.Model):
    _name = "l10n_cr.ubicacion.barrio"
    _description = "Barrio o poblado Costa Rica (catálogo FE)"
    _rec_name = "nombre"

    codigo = fields.Char(string="Código", required=True, index=True)
    nombre = fields.Char(string="Nombre", required=True)
    distrito_id = fields.Many2one(
        "l10n_cr.ubicacion.distrito",
        string="Distrito",
        required=True,
        ondelete="cascade",
    )

    def _puede_sincronizar_ubicaciones_cr(self):
        usuario = self.env.user
        return usuario.has_group("base.group_system") or usuario.has_group(
            "account.group_account_manager"
        )

    def action_sincronizar_ubicaciones_cr(self):
        """Importa provincias, cantones, distritos y barrios desde el XLSX oficial de Hacienda."""
        if not self._puede_sincronizar_ubicaciones_cr():
            raise UserError(
                _("Solo administradores del sistema o responsables de contabilidad pueden sincronizar ubicaciones.")
            )
        return self.sudo()._sincronizar_catalogo_ubicaciones_cr_desde_xlsx()

    def cron_sincronizar_desde_hacienda(self):
        """Cron: importa catálogo territorial desde el XLSX configurado (Hacienda)."""
        try:
            self.sudo()._sincronizar_catalogo_ubicaciones_cr_desde_xlsx()
        except Exception:  # pylint: disable=broad-except
            _logger.exception("ae360_fe: error en cron de sincronización ubicaciones CR")
        return True

    def _obtener_url_xlsx_codificacion_cr(self):
        icp = self.env["ir.config_parameter"].sudo()
        url = (icp.get_param("ae360_fe.ubicacion_cr_codificacion_url") or "").strip()
        return url or URL_DEFECTO_CODIFICACION_UBICACION_CR

    def _obtener_timeout_descarga_ubicacion_cr(self):
        icp = self.env["ir.config_parameter"].sudo()
        raw = icp.get_param("ae360_fe.ubicacion_cr_sync_timeout", "120")
        try:
            segundos = int(raw)
        except (TypeError, ValueError):
            segundos = 120
        return max(15, min(segundos, 3600))

    def _eliminar_barrios_placeholder_xx99(self, Barrio):
        """Quita barrios sintéticos antiguos (código 8 dígitos terminado en 99 de la API JSON previa).

        En el XLSX v4.4 analizado no aparece código de barrio 99; si Hacienda lo incorporara,
        convendría revisar esta limpieza.
        """
        candidatos = Barrio.search([]).filtered(
            lambda r: r.codigo
            and len(r.codigo) == 8
            and r.codigo.isdigit()
            and r.codigo.endswith("99")
        )
        if candidatos:
            candidatos.unlink()

    @api.model
    def _sincronizar_catalogo_ubicaciones_cr_desde_xlsx(self):
        url = self._obtener_url_xlsx_codificacion_cr()
        if not url.lower().startswith("https://"):
            raise UserError(_("La URL del archivo de codificación territorial debe usar HTTPS."))

        tiempo_espera = self._obtener_timeout_descarga_ubicacion_cr()
        try:
            contenido = _descargar_bytes_codificacion_ubicacion_cr(url, tiempo_espera)
        except urllib.error.HTTPError as exc:
            raise UserError(
                _("No se pudo descargar el XLSX (HTTP %(code)s). URL: %(url)s\n\n%(err)s")
                % {"code": exc.code, "url": url, "err": exc.reason or str(exc)}
            ) from exc
        except urllib.error.URLError as exc:
            raise UserError(
                _("No se pudo descargar el XLSX de ubicaciones. Compruebe la URL y la conexión.\n\n%(err)s")
                % {"err": exc.reason or str(exc)}
            ) from exc
        except OSError as exc:
            raise UserError(_("Error al descargar el XLSX de ubicaciones.\n\n%(err)s") % {"err": str(exc)}) from exc

        return self._importar_ubicaciones_cr_desde_bytes_xlsx(contenido, url)

    @api.model
    def importar_ubicaciones_cr_desde_bytes_xlsx(self, contenido: bytes, etiqueta_fuente=None):
        """Importa provincias, cantones, distritos y barrios desde bytes XLSX (descarga o archivo subido)."""
        etiqueta = etiqueta_fuente or _("archivo importado")
        return self._importar_ubicaciones_cr_desde_bytes_xlsx(contenido, etiqueta)

    @api.model
    def _importar_ubicaciones_cr_desde_bytes_xlsx(self, contenido: bytes, etiqueta_fuente: str):
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise UserError(
                _(
                    "No está instalada la librería openpyxl, necesaria para leer el Excel de Hacienda. "
                    "Instálela en el entorno Python del servidor (dependencia habitual de Odoo)."
                )
            ) from exc

        Provincia = self.env["l10n_cr.ubicacion.provincia"].sudo()
        Canton = self.env["l10n_cr.ubicacion.canton"].sudo()
        Distrito = self.env["l10n_cr.ubicacion.distrito"].sudo()
        Barrio = self.env["l10n_cr.ubicacion.barrio"].sudo()

        def upsert(modelo, codigo, vals):
            registro = modelo.search([("codigo", "=", codigo)], limit=1)
            if registro:
                registro.write(vals)
                return registro
            return modelo.create(dict(vals, codigo=codigo))

        try:
            libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
        except Exception as exc:
            raise UserError(
                _("El archivo no es un Excel válido (openpyxl).\n\n%(err)s") % {"err": str(exc)}
            ) from exc

        hoja = libro.active
        cache_provincia = {}
        cache_canton = {}
        cache_distrito = {}
        total_filas = 0

        for fila in hoja.iter_rows(min_row=2, min_col=1, max_col=9, values_only=True):
            prov_n = _entero_codigo_ubicacion(fila[1])
            nombre_prov = _texto_nombre_ubicacion(fila[2])
            cant_n = _entero_codigo_ubicacion(fila[3])
            nombre_cant = _texto_nombre_ubicacion(fila[4])
            dist_n = _entero_codigo_ubicacion(fila[5])
            nombre_dist = _texto_nombre_ubicacion(fila[6])
            bar_n = _entero_codigo_ubicacion(fila[7])
            nombre_bar = _texto_nombre_ubicacion(fila[8])

            if prov_n is None or cant_n is None or dist_n is None or bar_n is None:
                continue
            if not nombre_bar:
                continue

            cod_prov = f"{prov_n:02d}"
            cod_canton = f"{prov_n:02d}{cant_n:02d}"
            cod_distrito = f"{prov_n:02d}{cant_n:02d}{dist_n:02d}"
            cod_barrio = f"{prov_n:02d}{cant_n:02d}{dist_n:02d}{bar_n:02d}"

            if cod_prov not in cache_provincia:
                if not nombre_prov:
                    nombre_prov = cod_prov
                cache_provincia[cod_prov] = upsert(
                    Provincia,
                    cod_prov,
                    {"nombre": nombre_prov},
                )
            reg_prov = cache_provincia[cod_prov]

            if cod_canton not in cache_canton:
                if not nombre_cant:
                    nombre_cant = cod_canton
                cache_canton[cod_canton] = upsert(
                    Canton,
                    cod_canton,
                    {
                        "nombre": nombre_cant,
                        "provincia_id": reg_prov.id,
                    },
                )
            reg_canton = cache_canton[cod_canton]

            if cod_distrito not in cache_distrito:
                if not nombre_dist:
                    nombre_dist = cod_distrito
                cache_distrito[cod_distrito] = upsert(
                    Distrito,
                    cod_distrito,
                    {
                        "nombre": nombre_dist,
                        "canton_id": reg_canton.id,
                    },
                )
            reg_distrito = cache_distrito[cod_distrito]

            upsert(
                Barrio,
                cod_barrio,
                {
                    "nombre": nombre_bar,
                    "distrito_id": reg_distrito.id,
                },
            )
            total_filas += 1

        libro.close()

        if not total_filas:
            raise UserError(
                _("No se leyeron filas de datos del Excel. Compruebe que el archivo sea «Codificación ubicación» de Hacienda.")
            )

        self._eliminar_barrios_placeholder_xx99(Barrio)

        total_provincias = len(cache_provincia)
        total_cantones = len(cache_canton)
        total_distritos = len(cache_distrito)
        total_barrios_bd = Barrio.search_count([])

        _logger.info(
            "ae360_fe: ubicaciones CR importadas desde XLSX (fuente=%s, filas=%s, prov=%s, can=%s, dist=%s, barrios_bd=%s).",
            etiqueta_fuente,
            total_filas,
            total_provincias,
            total_cantones,
            total_distritos,
            total_barrios_bd,
        )

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Ubicaciones Costa Rica"),
                "message": _(
                    "Catálogo importado desde el Excel de Hacienda: %(filas)s barrios (filas) procesados; "
                    "%(p)s provincias, %(c)s cantones, %(d)s distritos distintos; "
                    "total de registros barrio en base: %(b)s."
                )
                % {
                    "filas": total_filas,
                    "p": total_provincias,
                    "c": total_cantones,
                    "d": total_distritos,
                    "b": total_barrios_bd,
                },
                "type": "success",
                "sticky": False,
            },
        }
