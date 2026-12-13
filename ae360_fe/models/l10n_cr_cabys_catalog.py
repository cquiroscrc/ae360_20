# -*- coding: utf-8 -*-
"""Catálogo CABYS local: sincronización desde el XLSX oficial del BCCR."""

import hashlib
import io
import logging
import unicodedata
import urllib.error
import urllib.request
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

_logger = logging.getLogger(__name__)

try:
    from openpyxl import load_workbook
except ImportError:  # pragma: no cover
    load_workbook = None

# URL pública del catálogo (mismo archivo que documentan scripts de la comunidad sobre el BCCR).
URL_CABYS_BCCR_DEFECTO = (
    "https://www.bccr.fi.cr/indicadores-economicos/cabys/"
    "Catalogo-de-bienes-servicios.xlsx"
)
NOMBRE_HOJA_CABYS = "Catálogo"

# Variantes de nombres de columna que han usado distintas versiones del XLSX
COL_INCLUYE_VARIANTES = {
    "Incluye", "Nota Incluye", "Notas Incluye",
    "Nota explicativa 1. Incluye",
}
COL_EXCLUYE_VARIANTES = {
    "Excluye", "Nota Excluye", "Notas Excluye",
    "Nota explicativa 2. Excluye",
}


def _normalizar_texto_clave(valor):
    if valor is None:
        return ""
    texto = str(valor).strip().lower()
    return "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )


def _codigo_celda_a_texto(valor):
    if valor is None or valor == "":
        return ""
    if isinstance(valor, float):
        if valor == int(valor):
            return str(int(valor))
        return str(valor).rstrip("0").rstrip(".") if "." in str(valor) else str(valor)
    s = str(valor).strip()
    if s.endswith(".0") and s[:-2].isdigit():
        return s[:-2]
    return s


def _impuesto_a_texto_y_tarifa(valor):
    """Devuelve (texto crudo, tarifa IVA en porcentaje 0–100)."""
    if valor is None or str(valor).strip() == "" or str(valor).strip().lower() in ("na", "nan", "none"):
        return "", 0.0
    if isinstance(valor, (int, float)):
        f = float(valor)
        if 0 < f <= 1.0:
            return (f"{int(round(f * 100))}%", f * 100.0)
        return (str(valor), f)
    s = str(valor).strip()
    sl = s.lower()
    if "exento" in sl:
        return (s, 0.0)
    if "%" in s:
        try:
            num = float(s.replace("%", "").replace(",", ".").strip())
            return (s, num)
        except ValueError:
            return (s, 0.0)
    try:
        num = float(s.replace(",", "."))
        if 0 < num <= 1.0:
            return (s, num * 100.0)
        return (s, num)
    except ValueError:
        return (s, 0.0)


def _construir_mapa_encabezados(fila_valores):
    """Nombre de columna Excel (tal cual) -> índice."""
    mapa = {}
    for indice, celda in enumerate(fila_valores):
        if celda is None or str(celda).strip() == "":
            continue
        clave = str(celda).strip()
        mapa[clave] = indice
    return mapa


def _indice_por_claves_normalizadas(mapa, candidatos_normalizados):
    for nombre_original, indice in mapa.items():
        if _normalizar_texto_clave(nombre_original) in candidatos_normalizados:
            return indice
    return None


def _fila_es_encabezado_cabys(fila_valores):
    candidatos = {"categoria 9", "categoría 9"}
    for celda in fila_valores:
        if celda is None:
            continue
        if _normalizar_texto_clave(celda) in candidatos:
            return True
    return False


def _texto_celda_opcional(fila_valores, indice_columna):
    if indice_columna is None or indice_columna >= len(fila_valores):
        return ""
    valor = fila_valores[indice_columna]
    if valor is None:
        return ""
    return str(valor).strip()


def _extraer_fila_cabys(fila_valores, mapa_encabezados):
    idx_codigo = _indice_por_claves_normalizadas(
        mapa_encabezados,
        {
            _normalizar_texto_clave("Categoría 9"),
            _normalizar_texto_clave("Categoria 9"),
        },
    )
    idx_desc = _indice_por_claves_normalizadas(
        mapa_encabezados,
        {
            _normalizar_texto_clave("Descripción (categoría 9)"),
            _normalizar_texto_clave("Descripcion (categoria 9)"),
        },
    )
    idx_imp = _indice_por_claves_normalizadas(
        mapa_encabezados,
        {_normalizar_texto_clave("Impuesto")},
    )
    idx_incluye = _indice_por_claves_normalizadas(
        mapa_encabezados,
        {_normalizar_texto_clave(v) for v in COL_INCLUYE_VARIANTES},
    )
    idx_excluye = _indice_por_claves_normalizadas(
        mapa_encabezados,
        {_normalizar_texto_clave(v) for v in COL_EXCLUYE_VARIANTES},
    )
    if idx_codigo is None or idx_desc is None:
        return None
    codigo = _codigo_celda_a_texto(
        fila_valores[idx_codigo] if idx_codigo < len(fila_valores) else ""
    )
    if not codigo:
        return None
    descripcion = fila_valores[idx_desc] if idx_desc < len(fila_valores) else ""
    descripcion = (str(descripcion).strip() if descripcion is not None else "") or _("(Sin descripción)")

    jerarquia_partes = []
    codigos_jerarquia = []
    for nivel in range(1, 9):
        etiqueta_desc_a = f"Descripción (categoría {nivel})"
        etiqueta_desc_b = f"Descripcion (categoria {nivel})"
        etiqueta_cod_a = f"Código (categoría {nivel})"
        etiqueta_cod_b = f"Codigo (categoria {nivel})"
        idx_cat = None
        for nombre_original, indice in mapa_encabezados.items():
            n_norm = _normalizar_texto_clave(nombre_original)
            if n_norm in (
                _normalizar_texto_clave(etiqueta_desc_a),
                _normalizar_texto_clave(etiqueta_desc_b),
            ):
                idx_cat = indice
                break
        idx_cod_cat = None
        etiqueta_cat_a = f"Categoría {nivel}"
        etiqueta_cat_b = f"Categoria {nivel}"
        for nombre_original, indice in mapa_encabezados.items():
            n_norm = _normalizar_texto_clave(nombre_original)
            if n_norm in (
                _normalizar_texto_clave(etiqueta_cod_a),
                _normalizar_texto_clave(etiqueta_cod_b),
                _normalizar_texto_clave(etiqueta_cat_a),
                _normalizar_texto_clave(etiqueta_cat_b),
            ):
                idx_cod_cat = indice
                break
        if idx_cat is not None and idx_cat < len(fila_valores):
            val = fila_valores[idx_cat]
            if val is not None and str(val).strip():
                jerarquia_partes.append(str(val).strip())
        if idx_cod_cat is not None and idx_cod_cat < len(fila_valores):
            val_cod = fila_valores[idx_cod_cat]
            if val_cod is not None and str(val_cod).strip():
                codigos_jerarquia.append(str(val_cod).strip())

    impuesto_raw, impuesto_tarifa = "", 0.0
    if idx_imp is not None and idx_imp < len(fila_valores):
        impuesto_raw, impuesto_tarifa = _impuesto_a_texto_y_tarifa(fila_valores[idx_imp])

    texto_incluye = _texto_celda_opcional(fila_valores, idx_incluye)
    texto_excluye = _texto_celda_opcional(fila_valores, idx_excluye)

    return {
        "codigo": codigo,
        "descripcion": descripcion[:4096] if len(descripcion) > 4096 else descripcion,
        "categoria_descripcion_path": "\n".join(jerarquia_partes) if jerarquia_partes else False,
        "categoria_codigo_path": "\n".join(codigos_jerarquia) if codigos_jerarquia else False,
        "impuesto_raw": impuesto_raw or False,
        "impuesto_tarifa": impuesto_tarifa,
        "nota_incluye": texto_incluye or False,
        "nota_excluye": texto_excluye or False,
    }


class L10nCrCabysCatalog(models.Model):
    _name = "l10n_cr.cabys.catalog"
    _description = "Catálogo CABYS Costa Rica"
    _order = "codigo"
    _rec_name = "name"

    name = fields.Char(string="CABYS", compute="_compute_name", store=True)
    active = fields.Boolean(default=True)
    codigo = fields.Char(string="Código CABYS", required=True, index=True)
    descripcion = fields.Char(string="Descripción", required=True, index=True)
    categoria_codigo_path = fields.Char(string="Jerarquía de códigos")
    categoria_descripcion_path = fields.Text(string="Jerarquía")
    impuesto_raw = fields.Char(string="Impuesto")
    impuesto_tarifa = fields.Float(string="Tarifa IVA", digits=(16, 4))
    nota_incluye = fields.Text(string="Incluye")
    nota_excluye = fields.Text(string="Excluye")
    source_url = fields.Char(string="Fuente", readonly=True)
    source_hash = fields.Char(string="SHA256", readonly=True)
    source_fetched_at = fields.Datetime(string="Sincronizado el", readonly=True)

    _sql_constraints = [
        ("codigo_unique", "unique(codigo)", "El código CABYS ya existe en el catálogo local."),
    ]

    @api.depends("codigo", "descripcion")
    def _compute_name(self):
        for registro in self:
            partes = [p for p in (registro.codigo, registro.descripcion) if p]
            if len(partes) == 2:
                registro.name = f"[{partes[0]}] {partes[1]}"
            elif partes:
                registro.name = partes[0]
            else:
                registro.name = ""

    def name_get(self):
        return [(r.id, f"[{r.codigo}] {r.descripcion}") for r in self]

    @api.model
    def name_search(self, name="", args=None, operator="ilike", limit=100):
        args = args or []
        if not name:
            return self.search(args, limit=limit).name_get()
        dominio = Domain.AND(
            [
                args,
                [
                    "|",
                    "|",
                    ("codigo", operator, name),
                    ("descripcion", operator, name),
                    ("categoria_descripcion_path", operator, name),
                ],
            ]
        )
        return self.search(dominio, limit=limit).name_get()

    @api.model
    def cron_sync_from_source(self):
        try:
            self.sudo()._importar_cabys_desde_bccr()
        except Exception:  # pylint: disable=broad-except
            _logger.exception("ae360_fe: error en cron de sincronización CABYS")
        return True

    def action_sync_from_source(self):
        """Botón en vista lista/form: importa desde URL configurada o URL por defecto del BCCR."""
        if not (
            self.env.user.has_group("base.group_system")
            or self.env.user.has_group("account.group_account_manager")
        ):
            raise UserError(_("Solo administradores o responsables de contabilidad pueden sincronizar CABYS."))
        return self.sudo()._importar_cabys_desde_bccr()

    @api.model
    def _importar_cabys_desde_bccr(self):
        if load_workbook is None:
            raise UserError(
                _(
                    "No está instalada la librería openpyxl, necesaria para leer el catálogo XLSX. "
                    "Instálela en el entorno Python del servidor (dependencia estándar de Odoo)."
                )
            )
        icp = self.env["ir.config_parameter"].sudo()
        url = (icp.get_param("ae360_fe.cabys_source_url") or "").strip() or URL_CABYS_BCCR_DEFECTO

        solicitud = urllib.request.Request(
            url,
            headers={"User-Agent": "AE360-FE-Odoo/1.0 (sincronización CABYS; +https://ae360.pro)"},
        )
        try:
            with urllib.request.urlopen(solicitud, timeout=240) as respuesta:
                contenido = respuesta.read()
        except urllib.error.HTTPError as exc:
            raise UserError(
                _("No se pudo descargar el catálogo (HTTP %(code)s). URL: %(url)s")
                % {"code": exc.code, "url": url}
            ) from exc
        except urllib.error.URLError as exc:
            raise UserError(
                _("No se pudo descargar el catálogo CABYS. Compruebe la URL o la conexión a Internet.\n\n%(err)s")
                % {"err": exc.reason or str(exc)}
            ) from exc

        return self._importar_cabys_desde_contenido_xlsx(contenido, url)

    @api.model
    def importar_cabys_desde_bytes(self, contenido: bytes, url_fuente=None):
        """Importa CABYS desde bytes XLSX (descarga previa o archivo subido)."""
        etiqueta = url_fuente or _("archivo importado")
        return self._importar_cabys_desde_contenido_xlsx(contenido, etiqueta)

    @api.model
    def _importar_cabys_desde_contenido_xlsx(self, contenido: bytes, url_fuente: str):
        if load_workbook is None:
            raise UserError(
                _(
                    "No está instalada la librería openpyxl, necesaria para leer el catálogo XLSX. "
                    "Instálela en el entorno Python del servidor (dependencia estándar de Odoo)."
                )
            )
        digest = hashlib.sha256(contenido).hexdigest()
        try:
            libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
        except Exception as exc:  # pylint: disable=broad-except
            raise UserError(
                _("El archivo no es un Excel válido (openpyxl).\n\n%(err)s") % {"err": str(exc)}
            ) from exc

        if NOMBRE_HOJA_CABYS in libro.sheetnames:
            hoja = libro[NOMBRE_HOJA_CABYS]
        else:
            hoja = libro.active
            _logger.warning(
                "ae360_fe: hoja «%s» no encontrada en CABYS; se usa la hoja activa «%s».",
                NOMBRE_HOJA_CABYS,
                hoja.title,
            )

        mapa_encabezados = None
        filas_parseadas = []
        for fila in hoja.iter_rows(values_only=True):
            if mapa_encabezados is None:
                if _fila_es_encabezado_cabys(fila):
                    mapa_encabezados = _construir_mapa_encabezados(fila)
                continue
            if not mapa_encabezados:
                continue
            extraido = _extraer_fila_cabys(fila, mapa_encabezados)
            if extraido:
                filas_parseadas.append(extraido)

        libro.close()

        # El XLSX puede repetir códigos en distintas filas; conservar la última ocurrencia.
        unicos_por_codigo = {}
        for fila_datos in filas_parseadas:
            unicos_por_codigo[fila_datos["codigo"]] = fila_datos
        filas_parseadas = list(unicos_por_codigo.values())

        if not mapa_encabezados:
            raise UserError(
                _(
                    "No se encontró la fila de encabezados esperada (columna «Categoría 9»). "
                    "El formato del archivo del BCCR pudo cambiar: indique otra URL en la configuración del panel FE "
                    "o contacte a soporte AE360."
                )
            )
        if not filas_parseadas:
            raise UserError(_("No se leyeron filas de datos del archivo CABYS."))

        Catalogo = self.env["l10n_cr.cabys.catalog"].sudo()
        ahora = fields.Datetime.now()
        tam_lote = 400
        total_creados = 0
        total_actualizados = 0

        for inicio in range(0, len(filas_parseadas), tam_lote):
            lote = filas_parseadas[inicio : inicio + tam_lote]
            codigos = [f["codigo"] for f in lote]
            existentes = {r.codigo: r for r in Catalogo.search([("codigo", "in", codigos)])}
            vals_crear = []
            for fila_datos in lote:
                cod = fila_datos["codigo"]
                vals_comunes = {
                    "descripcion": fila_datos["descripcion"],
                    "categoria_descripcion_path": fila_datos["categoria_descripcion_path"],
                    "categoria_codigo_path": fila_datos.get("categoria_codigo_path", False),
                    "impuesto_raw": fila_datos["impuesto_raw"],
                    "impuesto_tarifa": fila_datos["impuesto_tarifa"],
                    "nota_incluye": fila_datos.get("nota_incluye", False),
                    "nota_excluye": fila_datos.get("nota_excluye", False),
                    "source_url": url_fuente,
                    "source_hash": digest,
                    "source_fetched_at": ahora,
                    "active": True,
                }
                if cod in existentes:
                    existentes[cod].write(vals_comunes)
                    total_actualizados += 1
                else:
                    vals_crear.append({**vals_comunes, "codigo": cod})
            if vals_crear:
                Catalogo.create(vals_crear)
                total_creados += len(vals_crear)

        _logger.info(
            "ae360_fe: sincronización CABYS completada (%s filas leídas, +%s nuevos, %s actualizados). Fuente=%s",
            len(filas_parseadas),
            total_creados,
            total_actualizados,
            url_fuente,
        )

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Catálogo CABYS"),
                "message": _(
                    "Sincronización correcta: %(leidas)s líneas en el archivo, %(creados)s registros nuevos, "
                    "%(actualizados)s actualizados."
                )
                % {
                    "leidas": len(filas_parseadas),
                    "creados": total_creados,
                    "actualizados": total_actualizados,
                },
                "type": "success",
                "sticky": False,
            },
        }
