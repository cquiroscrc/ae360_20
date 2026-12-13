# -*- coding: utf-8 -*-
"""
Reglas Hacienda CR v4.4 — línea de detalle / surtido (anexo p. 29 del PDF tabulado).

Incluye reglas con catálogo vía ``ContextoValidacionFeV44`` (Opción A):
- «FormaFarmaceutica» obligatoria si el CABYS de línea exige medicamento (Nota 19); catálogo de códigos.
- «DetalleSurtido» obligatorio si el CABYS de línea exige surtido (nota 8).
- «CodigoCABYSSurtido» contra catálogo local salvo excepción NC/ND Nota 9 códigos 08/09 en referencia.

Los demás campos de «LineaDetalleSurtido» (p. 30: unidad Nota 15, montos, descuentos, etc.) se validan en
``validacion_linea_detalle_p30_hacienda_cr``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from odoo import _

from .contexto_validacion_fe_v44 import (
    obtener_contexto_validacion_fe_v44,
    raiz_nc_nd_excluye_validacion_catalogo_cabys_surtido,
)
from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_por_nombre,
    _hijos_directos_texto,
)
from .validacion_detalle_servicio_hacienda_cr import listar_lineas_detalle_servicio_por_raiz
from .validacion_linea_detalle_campos_producto_hacienda_cr import _linea_declara_surtido
from .validacion_linea_detalle_p30_hacienda_cr import validar_linea_detalle_surtido_tabla_p30

if TYPE_CHECKING:
    from lxml.etree import _Element

# Tabla p. 29 — 1=obligatorio, 2=condicional, 4=no aplica.
_COND_FORMA_FARMACEUTICA: dict[str, int] = {
    "FE": 2,
    "FEE": 2,
    "FEC": 2,
    "TE": 2,
    "NC": 2,
    "ND": 2,
    "REP": 4,
}
_COND_DETALLE_SURTIDO: dict[str, int] = {
    "FE": 2,
    "FEE": 2,
    "FEC": 4,
    "TE": 2,
    "NC": 2,
    "ND": 2,
    "REP": 4,
}

_LONGITUD_FORMA_FARMACEUTICA = 3
_MAX_LINEAS_DETALLE_SURTIDO = 20


def _obtener_contexto_validacion():
    try:
        return obtener_contexto_validacion_fe_v44()
    except RuntimeError as exc:
        raise ErrorValidacionReglasHacienda(
            _(
                "FE validation context is missing. Build it with model "
                "«ae360.fe.validacion.contexto» (method construir_contexto_validacion_fe_v44)."
            )
        ) from exc


def _campo_no_aplica(condicion: int) -> bool:
    return condicion == 4


def _validar_forma_farmaceutica_linea(
    hijos: dict[str, str],
    tipo_doc: str,
    indice_linea: int,
    cabys_linea: str,
) -> None:
    cond = _COND_FORMA_FARMACEUTICA[tipo_doc]
    valor = (hijos.get("FormaFarmaceutica") or "").strip()
    if _campo_no_aplica(cond) and valor:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/FormaFarmaceutica» does not apply to "
                "«REP» (annex table p. 29); it must not be reported."
            )
            % {"doc": tipo_doc, "i": indice_linea}
        )
    ctx = _obtener_contexto_validacion()
    exige = len(cabys_linea) == 13 and cabys_linea.isdigit() and ctx.cabys_requiere_forma_farmaceutica(cabys_linea)
    if exige and not valor:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «LineaDetalle[%(i)s]»: the CABYS indicates a drug with sanitary registration "
                "(Note 19); «FormaFarmaceutica» is mandatory (3 characters from the catalogue)."
            )
            % {"doc": tipo_doc, "i": indice_linea}
        )
    if not valor:
        return
    if len(valor) != _LONGITUD_FORMA_FARMACEUTICA:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «LineaDetalle[%(i)s]/FormaFarmaceutica» must be exactly %(n)s characters when "
                "reported (Note 19 / p. 29; received: %(len)s)."
            )
            % {"doc": tipo_doc, "i": indice_linea, "n": _LONGITUD_FORMA_FARMACEUTICA, "len": len(valor)}
        )
    if not ctx.forma_farmaceutica_codigo_valido(valor):
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «LineaDetalle[%(i)s]/FormaFarmaceutica» «%(cod)s» is not in the local "
                "pharmaceutical-form catalogue (Note 19)."
            )
            % {"doc": tipo_doc, "i": indice_linea, "cod": valor}
        )


def _validar_bloque_detalle_surtido(
    raiz: _Element,
    linea: _Element,
    tipo_doc: str,
    indice_linea: int,
    cabys_linea: str,
) -> None:
    cond_surtido = _COND_DETALLE_SURTIDO[tipo_doc]
    nodos_surtido = _hijos_directos_por_nombre(linea, "DetalleSurtido")
    declara = _linea_declara_surtido(linea)
    ctx = _obtener_contexto_validacion()
    exige_surtido = (
        len(cabys_linea) == 13
        and cabys_linea.isdigit()
        and ctx.cabys_requiere_detalle_surtido(cabys_linea)
    )

    if _campo_no_aplica(cond_surtido):
        if declara:
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «DetalleSurtido» does not apply to this voucher type (annex table p. 29); "
                    "it must not be used in «LineaDetalle[%(i)s]»."
                )
                % {"doc": tipo_doc, "i": indice_linea}
            )
        return

    if exige_surtido and not declara:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «LineaDetalle[%(i)s]»: the CABYS indicates assortment/package/combo (note 8); "
                "report «DetalleSurtido» with «LineaDetalleSurtido»."
            )
            % {"doc": tipo_doc, "i": indice_linea}
        )

    if not declara:
        return

    excluye_catalogo_surtido = raiz_nc_nd_excluye_validacion_catalogo_cabys_surtido(raiz)

    for indice_bloque, bloque in enumerate(nodos_surtido, start=1):
        if not list(bloque):
            continue
        lineas_surtido = _hijos_directos_por_nombre(bloque, "LineaDetalleSurtido")
        if not lineas_surtido:
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «LineaDetalle[%(i)s]/DetalleSurtido[%(b)s]» must include at least one "
                    "«LineaDetalleSurtido» (condition 1, p. 29)."
                )
                % {"doc": tipo_doc, "i": indice_linea, "b": indice_bloque}
            )
        if len(lineas_surtido) > _MAX_LINEAS_DETALLE_SURTIDO:
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «LineaDetalle[%(i)s]/DetalleSurtido[%(b)s]» allows at most %(max)s "
                    "«LineaDetalleSurtido» (XSD / p. 29)."
                )
                % {"doc": tipo_doc, "i": indice_linea, "b": indice_bloque, "max": _MAX_LINEAS_DETALLE_SURTIDO}
            )
        for indice_ls, linea_surtido in enumerate(lineas_surtido, start=1):
            campos = _hijos_directos_texto(linea_surtido)
            cabys = (campos.get("CodigoCABYSSurtido") or "").strip()
            if not cabys:
                raise ErrorValidacionReglasHacienda(
                    _(
                        "[%(doc)s] «LineaDetalle[%(i)s]/DetalleSurtido[%(b)s]/LineaDetalleSurtido[%(ls)s]/"
                        "CodigoCABYSSurtido» is mandatory (annex table p. 29)."
                    )
                    % {"doc": tipo_doc, "i": indice_linea, "b": indice_bloque, "ls": indice_ls}
                )
            if len(cabys) != 13 or not cabys.isdigit():
                raise ErrorValidacionReglasHacienda(
                    _(
                        "[%(doc)s] «CodigoCABYSSurtido» must be exactly 13 digits (Note 17 / p. 29; "
                        "main line %(i)s, surtido %(ls)s: received %(cabys)r)."
                    )
                    % {"doc": tipo_doc, "i": indice_linea, "ls": indice_ls, "cabys": cabys}
                )
            if not excluye_catalogo_surtido and not ctx.cabys_esta_en_catalogo_local(cabys):
                raise ErrorValidacionReglasHacienda(
                    _(
                        "[%(doc)s] «CodigoCABYSSurtido» %(cabys)r is not listed in the local CABYS catalogue "
                        "(Note 17; main line %(i)s, surtido %(ls)s)."
                    )
                    % {"doc": tipo_doc, "cabys": cabys, "i": indice_linea, "ls": indice_ls}
                )
            validar_linea_detalle_surtido_tabla_p30(
                linea_surtido, tipo_doc, indice_linea, indice_bloque, indice_ls
            )


def _validar_una_linea_p29(raiz: _Element, linea: _Element, tipo_doc: str, indice_linea: int) -> None:
    hijos = _hijos_directos_texto(linea)
    cabys_linea = (hijos.get("CodigoCABYS") or "").strip()
    _validar_forma_farmaceutica_linea(hijos, tipo_doc, indice_linea, cabys_linea)
    _validar_bloque_detalle_surtido(raiz, linea, tipo_doc, indice_linea, cabys_linea)


def aplicar_validacion_linea_detalle_p29_hacienda_v44(raiz: _Element) -> None:
    """
    Anexo p. 29 — FormaFarmaceutica, DetalleSurtido, LineaDetalleSurtido, CodigoCABYSSurtido.

    Tras cada «CodigoCABYSSurtido» válido en catálogo, aplica también el anexo p. 30
    (``validar_linea_detalle_surtido_tabla_p30``).

    Requiere ``ContextoValidacionFeV44`` activo (inyectado por ``aplicar_todas_validaciones_hacienda_v44``).
    """
    tipo_doc, lineas = listar_lineas_detalle_servicio_por_raiz(raiz)
    if not tipo_doc or not lineas:
        return

    for indice_linea, linea in enumerate(lineas, start=1):
        _validar_una_linea_p29(raiz, linea, tipo_doc, indice_linea)
