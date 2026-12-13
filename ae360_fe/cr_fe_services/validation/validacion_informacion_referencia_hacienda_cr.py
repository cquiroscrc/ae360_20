# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — InformacionReferencia (Notas 9 and 10)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
from typing import TYPE_CHECKING

from odoo import _

from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_por_nombre,
    _hijos_directos_texto,
    _nombre_local,
    mapeo_raiz_a_tipo_documento,
)
from .contexto_validacion_fe_v44 import codigo_catalogo_fe_valido

if TYPE_CHECKING:
    from lxml.etree import _Element

_COND_BLOQUE_REFERENCIA: dict[str, int] = {
    "FE": 2,
    "FEE": 3,
    "FEC": 1,
    "TE": 3,
    "NC": 1,
    "ND": 1,
    "REP": 1,
}
_COND_CODIGO_REFERENCIA: dict[str, int] = {
    "FE": 2,
    "FEE": 2,
    "FEC": 1,
    "TE": 2,
    "NC": 1,
    "ND": 1,
    "REP": 2,
}
_COND_RAZON_REFERENCIA: dict[str, int] = {
    "FE": 2,
    "FEE": 2,
    "FEC": 2,
    "TE": 2,
    "NC": 1,
    "ND": 1,
    "REP": 2,
}
_MAX_BLOQUES = 10
_MIN_RAZON = 3
_MAX_RAZON = 180
_MAX_NUMERO = 50
_CODIGOS_NUMERO_CLAVE = frozenset({"01", "02", "03", "04", "09", "11", "12", "15", "17", "18", "19", "20"})
_CODIGOS_TIPODOC_REP = frozenset({"01", "04", "07", "08", "10", "20"})
_RE_CLAVE_50 = re.compile(r"^[A-Za-z0-9]{50}$")
_MAX_ANTIGUEDAD_REFERENCIA = timedelta(days=3650)


def _parse_fecha_referencia(texto: str) -> datetime:
    try:
        return datetime.fromisoformat(texto.replace("Z", "+00:00"))
    except (ValueError, TypeError) as exc:
        raise ErrorValidacionReglasHacienda(
            _("«InformacionReferencia/FechaEmisionIR» no tiene un formato xs:dateTime válido: %(val)r.")
            % {"val": texto}
        ) from exc


def _existe_exoneracion_tipo_doc_11(raiz: _Element) -> bool:
    for linea in _hijos_directos_por_nombre(raiz, "DetalleServicio"):
        for detalle in _hijos_directos_por_nombre(linea, "LineaDetalle"):
            for impuesto in _hijos_directos_por_nombre(detalle, "Impuesto"):
                for exoneracion in _hijos_directos_por_nombre(impuesto, "Exoneracion"):
                    tipo_doc = _hijos_directos_texto(exoneracion).get("TipoDocumentoEX1", "").strip()
                    if tipo_doc == "11":
                        return True
    return False


def _validar_bloque_referencia(nodo: _Element, tipo_doc: str, indice: int) -> None:
    path = f"[{tipo_doc}] «InformacionReferencia[{indice}]»"
    h = _hijos_directos_texto(nodo)

    tipo_doc_ir = h.get("TipoDocIR", "").strip()
    if not tipo_doc_ir:
        raise ErrorValidacionReglasHacienda(_("%(path)s/«TipoDocIR» es obligatorio.") % {"path": path})
    if not codigo_catalogo_fe_valido("nota10_tipo_doc_referencia", tipo_doc_ir):
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«TipoDocIR» %(val)r no corresponde a un código válido de la Nota 10.")
            % {"path": path, "val": tipo_doc_ir}
        )
    if tipo_doc_ir == "16" and tipo_doc != "FEC":
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«TipoDocIR» 16 solo se permite para FEC.") % {"path": path}
        )
    if tipo_doc == "REP" and tipo_doc_ir not in _CODIGOS_TIPODOC_REP:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«TipoDocIR» %(val)r no está permitido en REP.") % {"path": path, "val": tipo_doc_ir}
        )
    if tipo_doc_ir == "99":
        otros = h.get("TipoDocRefOTRO", "")
        n = len(otros)
        if n < 5 or n > 100:
            raise ErrorValidacionReglasHacienda(
                _("%(path)s/«TipoDocRefOTRO» debe tener entre 5 y 100 caracteres cuando «TipoDocIR» es '99'.")
                % {"path": path}
            )

    numero = h.get("Numero", "").strip()
    requiere_campos = tipo_doc_ir != "13"
    if requiere_campos and not numero:
        raise ErrorValidacionReglasHacienda(_("%(path)s/«Numero» es obligatorio.") % {"path": path})
    if numero and len(numero) > _MAX_NUMERO:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Numero» permite como máximo %(max)s caracteres (recibido: %(n)s).")
            % {"path": path, "max": _MAX_NUMERO, "n": len(numero)}
        )
    codigo = h.get("Codigo", "").strip()
    if numero and codigo in _CODIGOS_NUMERO_CLAVE and not _RE_CLAVE_50.fullmatch(numero):
        raise ErrorValidacionReglasHacienda(
            _(
                "%(path)s/«Numero» debe ser una clave de 50 caracteres alfanuméricos "
                "para el código de referencia %(cod)s."
            )
            % {"path": path, "cod": codigo}
        )

    fecha = h.get("FechaEmisionIR", "").strip()
    if not fecha:
        raise ErrorValidacionReglasHacienda(_("%(path)s/«FechaEmisionIR» es obligatorio.") % {"path": path})
    fecha_ref = _parse_fecha_referencia(fecha)
    ahora = datetime.now(tz=timezone.utc)
    fecha_cmp = fecha_ref if fecha_ref.tzinfo else fecha_ref.replace(tzinfo=timezone.utc)
    if ahora - fecha_cmp > _MAX_ANTIGUEDAD_REFERENCIA:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«FechaEmisionIR» no puede tener una antigüedad mayor a 10 años.") % {"path": path}
        )

    cond_codigo = _COND_CODIGO_REFERENCIA[tipo_doc]
    if requiere_campos and cond_codigo == 1 and not codigo:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Codigo» es obligatorio (condición 1).") % {"path": path}
        )
    if requiere_campos and not codigo:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Codigo» es obligatorio cuando «TipoDocIR» es distinto de 13.") % {"path": path}
        )
    if codigo:
        if not codigo_catalogo_fe_valido("nota9_codigo_referencia", codigo):
            raise ErrorValidacionReglasHacienda(
                _("%(path)s/«Codigo» %(val)r no corresponde a un código válido de la Nota 9.")
                % {"path": path, "val": codigo}
            )
        if codigo == "17" and tipo_doc != "REP":
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/«Codigo» 17 (pago a comprobante electrónico) es de uso "
                    "exclusivo del recibo electrónico de pago."
                )
                % {"path": path}
            )
        if codigo == "99":
            otro = h.get("CodigoReferenciaOTRO", "")
            n = len(otro)
            if n < 5 or n > 100:
                raise ErrorValidacionReglasHacienda(
                    _(
                        "%(path)s/«CodigoReferenciaOTRO» debe tener entre 5 y 100 caracteres "
                        "cuando «Codigo» es '99'."
                    )
                    % {"path": path}
                )

    cond_razon = _COND_RAZON_REFERENCIA[tipo_doc]
    razon = h.get("Razon", "").strip()
    if requiere_campos and cond_razon == 1 and not razon:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Razon» es obligatorio (condición 1).") % {"path": path}
        )
    if requiere_campos and not razon:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Razon» es obligatorio cuando «TipoDocIR» es distinto de 13.") % {"path": path}
        )
    if razon:
        n = len(razon)
        if n < _MIN_RAZON or n > _MAX_RAZON:
            raise ErrorValidacionReglasHacienda(
                _("%(path)s/«Razon» debe tener entre %(min)s y %(max)s caracteres (recibido: %(n)s).")
                % {"path": path, "min": _MIN_RAZON, "max": _MAX_RAZON, "n": n}
            )


def aplicar_validacion_informacion_referencia_v44(raiz: _Element) -> None:
    """
    InformacionReferencia (Notas 9/10): obligatoria en NC, ND, FEC y REP; opcional en FE, TE y FEE.

    Odoo pre-validates NC/ND business data in ``account.move``; this module validates XML shape
    and catalog codes. Cross-reference with receptor tipo 05 + CondicionVenta 12 is in receptor module.
    """
    tipo_doc = mapeo_raiz_a_tipo_documento.get(_nombre_local(raiz))
    if not tipo_doc:
        return

    bloques = _hijos_directos_por_nombre(raiz, "InformacionReferencia")
    cond = _COND_BLOQUE_REFERENCIA[tipo_doc]
    if tipo_doc == "FE" and _existe_exoneracion_tipo_doc_11(raiz):
        cond = 1

    if cond == 1 and not bloques:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «InformacionReferencia» es obligatorio (condición 1).") % {"doc": tipo_doc}
        )
    if len(bloques) > _MAX_BLOQUES:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «InformacionReferencia» permite como máximo %(max)s bloques (recibidos: %(n)s).")
            % {"doc": tipo_doc, "max": _MAX_BLOQUES, "n": len(bloques)}
        )

    for indice, nodo in enumerate(bloques, start=1):
        _validar_bloque_referencia(nodo, tipo_doc, indice)
