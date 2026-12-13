# -*- coding: utf-8 -*-
"""
Reglas Hacienda CR v4.4 — línea de detalle según anexo (p. 28 del PDF tabulado).

Cubre en esta versión:
- «TipoTransaccion» (Nota 22; condiciones por tipo de comprobante en la tabla p. 28).
- «UnidadMedidaComercial» (opcional salvo no aplica en REP).
- «Detalle» (obligatorio; longitud 3–200 según tabla / XSD).
- «NumeroVINoSerie» (hasta 1000 repeticiones; 17 caracteres; Nota 6 / no aplica REP).
- «RegistroMedicamento» (100 caracteres; Nota 7 / no aplica REP).
- Cruce CABYS ↔ obligatoriedad de VIN y de «RegistroMedicamento» (Notas 6 y 7) vía
  ``ContextoValidacionFeV44`` (heurística en Odoo sobre texto del CABYS).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from odoo import _

from .catalogos_fe_hacienda_cr import CODIGOS_TIPO_TRANSACCION_NOTA_22
from .contexto_validacion_fe_v44 import obtener_contexto_validacion_fe_v44
from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_por_nombre,
    _hijos_directos_texto,
)
from .validacion_detalle_servicio_hacienda_cr import listar_lineas_detalle_servicio_por_raiz

if TYPE_CHECKING:
    from lxml.etree import _Element

# Condición del campo en tabla p. 28: 1=obligatorio, 2=condicional, 3=opcional, 4=no aplica.
_COND_TIPO_TRANSACCION: dict[str, int] = {
    "FE": 2,
    "FEE": 2,
    "FEC": 2,
    "TE": 4,
    "NC": 2,
    "ND": 2,
    "REP": 4,
}
_COND_UNIDAD_MEDIDA_COMERCIAL: dict[str, int] = {
    "FE": 3,
    "FEE": 3,
    "FEC": 3,
    "TE": 3,
    "NC": 3,
    "ND": 3,
    "REP": 4,
}
_COND_NUMERO_VIN: dict[str, int] = {
    "FE": 2,
    "FEE": 2,
    "FEC": 2,
    "TE": 2,
    "NC": 2,
    "ND": 2,
    "REP": 4,
}
_COND_REGISTRO_MEDICAMENTO: dict[str, int] = dict(_COND_NUMERO_VIN)

_MAX_UNIDAD_MEDIDA_COMERCIAL = 20
_MIN_DETALLE = 3
_MAX_DETALLE = 200
_MAX_NUMERO_VIN_SERIE = 17
_MAX_REPETICIONES_VIN = 1000
_MAX_REGISTRO_MEDICAMENTO = 100


def _campo_no_debe_informarse(condicion: int) -> bool:
    return condicion == 4


def _validar_tipo_transaccion_linea(
    hijos: dict[str, str],
    tipo_doc: str,
    indice_linea: int,
) -> None:
    cond = _COND_TIPO_TRANSACCION[tipo_doc]
    valor = (hijos.get("TipoTransaccion") or "").strip()
    if _campo_no_debe_informarse(cond) and valor:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/TipoTransaccion» does not apply to "
                "this voucher type (annex table p. 28); it must not be reported."
            )
            % {"doc": tipo_doc, "i": indice_linea}
        )
    if cond == 4:
        return
    if not valor:
        return
    if len(valor) != 2 or not valor.isdigit():
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/TipoTransaccion» must be exactly "
                "2 digits (Note 22; received: %(valor)r)."
            )
            % {"doc": tipo_doc, "i": indice_linea, "valor": valor}
        )
    if valor not in CODIGOS_TIPO_TRANSACCION_NOTA_22:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/TipoTransaccion» «%(cod)s» is not a "
                "valid Note 22 code."
            )
            % {"doc": tipo_doc, "i": indice_linea, "cod": valor}
        )


def _validar_unidad_medida_comercial_linea(
    hijos: dict[str, str],
    tipo_doc: str,
    indice_linea: int,
) -> None:
    cond = _COND_UNIDAD_MEDIDA_COMERCIAL[tipo_doc]
    valor = (hijos.get("UnidadMedidaComercial") or "").strip()
    if _campo_no_debe_informarse(cond) and valor:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/UnidadMedidaComercial» does not "
                "apply to «REP» (annex table p. 28); it must not be reported."
            )
            % {"doc": tipo_doc, "i": indice_linea}
        )
    if not valor:
        return
    if len(valor) > _MAX_UNIDAD_MEDIDA_COMERCIAL:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/UnidadMedidaComercial» must be at "
                "most %(max)s characters (annex table p. 28)."
            )
            % {"doc": tipo_doc, "i": indice_linea, "max": _MAX_UNIDAD_MEDIDA_COMERCIAL}
        )


def _validar_detalle_linea(
    hijos: dict[str, str],
    tipo_doc: str,
    indice_linea: int,
) -> None:
    # Condición 1 en la tabla p. 28 para todos los tipos allí listados.
    detalle = (hijos.get("Detalle") or "").strip()
    if not detalle:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/Detalle» is mandatory "
                "(condition 1, annex table p. 28)."
            )
            % {"doc": tipo_doc, "i": indice_linea}
        )
    longitud = len(detalle)
    if longitud < _MIN_DETALLE or longitud > _MAX_DETALLE:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/Detalle» must be between %(min)s "
                "and %(max)s characters (annex table p. 28; received: %(n)s)."
            )
            % {
                "doc": tipo_doc,
                "i": indice_linea,
                "min": _MIN_DETALLE,
                "max": _MAX_DETALLE,
                "n": longitud,
            }
        )


def _validar_numeros_vin_serie(linea: _Element, tipo_doc: str, indice_linea: int) -> None:
    cond = _COND_NUMERO_VIN[tipo_doc]
    nodos = _hijos_directos_por_nombre(linea, "NumeroVINoSerie")
    if _campo_no_debe_informarse(cond):
        textos = [(n.text or "").strip() for n in nodos if (n.text or "").strip()]
        if textos:
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «NumeroVINoSerie» does not apply to «REP» (annex table p. 28); it "
                    "must not be reported in «LineaDetalle[%(i)s]»."
                )
                % {"doc": tipo_doc, "i": indice_linea}
            )
        return
    if len(nodos) > _MAX_REPETICIONES_VIN:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/NumeroVINoSerie» allows at most "
                "%(max)s repetitions (annex table p. 28)."
            )
            % {"doc": tipo_doc, "i": indice_linea, "max": _MAX_REPETICIONES_VIN}
        )
    for indice_vin, nodo in enumerate(nodos, start=1):
        texto = (nodo.text or "").strip()
        if not texto:
            continue
        if len(texto) > _MAX_NUMERO_VIN_SERIE:
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «LineaDetalle[%(i)s]/NumeroVINoSerie[%(k)s]» allows at most %(max)s "
                    "characters (Note 6 / p. 28)."
                )
                % {
                    "doc": tipo_doc,
                    "i": indice_linea,
                    "k": indice_vin,
                    "max": _MAX_NUMERO_VIN_SERIE,
                }
            )


def _validar_registro_medicamento(hijos: dict[str, str], tipo_doc: str, indice_linea: int) -> None:
    cond = _COND_REGISTRO_MEDICAMENTO[tipo_doc]
    valor = (hijos.get("RegistroMedicamento") or "").strip()
    if _campo_no_debe_informarse(cond) and valor:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/RegistroMedicamento» does not "
                "apply to «REP» (annex table p. 28); it must not be reported."
            )
            % {"doc": tipo_doc, "i": indice_linea}
        )
    if not valor:
        return
    if len(valor) > _MAX_REGISTRO_MEDICAMENTO:
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «DetalleServicio/LineaDetalle[%(i)s]/RegistroMedicamento» allows at most "
                "%(max)s characters (Note 7 / p. 28)."
            )
            % {"doc": tipo_doc, "i": indice_linea, "max": _MAX_REGISTRO_MEDICAMENTO}
        )


def _obtener_contexto_validacion():
    try:
        return obtener_contexto_validacion_fe_v44()
    except RuntimeError as exc:
        raise ErrorValidacionReglasHacienda(
            _(
                "Falta el contexto de validación FE. Constrúyalo con el modelo "
                "«ae360.fe.validacion.contexto» (método construir_contexto_validacion_fe_v44)."
            )
        ) from exc


def _validar_reglas_cabys_contexto_p28(
    linea: _Element,
    hijos: dict[str, str],
    tipo_doc: str,
    indice_linea: int,
) -> None:
    """Notas 6 y 7 / p. 28: VIN y registro sanitario según CABYS de línea (contexto Odoo)."""
    cabys = (hijos.get("CodigoCABYS") or "").strip()
    if len(cabys) != 13 or not cabys.isdigit():
        return
    ctx = _obtener_contexto_validacion()

    if ctx.cabys_requiere_numero_vin_serie(cabys):
        nodos_vin = _hijos_directos_por_nombre(linea, "NumeroVINoSerie")
        if not any((n.text or "").strip() for n in nodos_vin):
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «LineaDetalle[%(i)s]»: el CABYS indica medio de transporte "
                    "(Nota 6); informe al menos un «NumeroVINoSerie» no vacío."
                )
                % {"doc": tipo_doc, "i": indice_linea}
            )

    if ctx.cabys_requiere_registro_medicamento(cabys):
        registro = (hijos.get("RegistroMedicamento") or "").strip()
        if not registro:
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] «LineaDetalle[%(i)s]»: el CABYS indica medicamento con registro "
                    "sanitario (Nota 7); «RegistroMedicamento» es obligatorio."
                )
                % {"doc": tipo_doc, "i": indice_linea}
            )


def _validar_una_linea_p28(linea: _Element, tipo_doc: str, indice_linea: int) -> None:
    hijos = _hijos_directos_texto(linea)
    _validar_tipo_transaccion_linea(hijos, tipo_doc, indice_linea)
    _validar_unidad_medida_comercial_linea(hijos, tipo_doc, indice_linea)
    _validar_detalle_linea(hijos, tipo_doc, indice_linea)
    _validar_numeros_vin_serie(linea, tipo_doc, indice_linea)
    _validar_registro_medicamento(hijos, tipo_doc, indice_linea)
    _validar_reglas_cabys_contexto_p28(linea, hijos, tipo_doc, indice_linea)


def aplicar_validacion_linea_detalle_p28_hacienda_v44(raiz: _Element) -> None:
    """
    Tabla del anexo — p. 28 (TipoTransaccion … RegistroMedicamento en «LineaDetalle»).

    Se ejecuta tras las reglas de p. 26–27 ya cubiertas en otros módulos.
    """
    tipo_doc, lineas = listar_lineas_detalle_servicio_por_raiz(raiz)
    if not tipo_doc or not lineas:
        return

    for indice_linea, linea in enumerate(lineas, start=1):
        _validar_una_linea_p28(linea, tipo_doc, indice_linea)
