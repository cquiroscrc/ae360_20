# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — FechaEmision (condition 1, all document types)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING

from odoo import _

from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_texto,
    _nombre_local,
    mapeo_raiz_a_tipo_documento,
)

if TYPE_CHECKING:
    from lxml.etree import _Element

_TOLERANCE_FUTURE = timedelta(minutes=15)

_POS_DIA_CLAVE = slice(3, 5)
_POS_MES_CLAVE = slice(5, 7)
_POS_ANNO_CLAVE = slice(7, 9)


def _parsear_fecha_emision(texto: str) -> datetime:
    """Parse xs:dateTime RFC3339; accepts 'Z' as +00:00."""
    try:
        return datetime.fromisoformat(texto.replace("Z", "+00:00"))
    except (ValueError, TypeError) as exc:
        raise ErrorValidacionReglasHacienda(
            _("«FechaEmision» is not a valid xs:dateTime (YYYY-MM-DDThh:mm:ss[Z|±hh:mm]): %(val)r.")
            % {"val": texto}
        ) from exc


def aplicar_validacion_fecha_emision_v44(raiz: _Element) -> None:
    """
    FechaEmision: condition 1 for all types.
    - xs:dateTime format (RFC 3339 section 5.6).
    - Must not be after current time (±15 min tolerance).
    - DD/MM/YY must match the date embedded in Clave (positions 3–8, note 4.1).
    """
    tipo = mapeo_raiz_a_tipo_documento.get(_nombre_local(raiz))
    if not tipo:
        return

    hijos = _hijos_directos_texto(raiz)
    texto_fecha = hijos.get("FechaEmision", "")

    if not texto_fecha:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «FechaEmision» is missing (condition 1: mandatory).") % {"doc": tipo}
        )

    fecha = _parsear_fecha_emision(texto_fecha)

    if fecha.tzinfo is not None:
        ahora_utc = datetime.now(timezone.utc)
        if fecha > ahora_utc + _TOLERANCE_FUTURE:
            raise ErrorValidacionReglasHacienda(
                _("[%(doc)s] «FechaEmision» (%(val)r) is in the future; future dates are not allowed.")
                % {"doc": tipo, "val": texto_fecha}
            )

    clave = hijos.get("Clave", "")
    if len(clave) == 50 and clave[3:9].isdigit():
        dia_clave = int(clave[_POS_DIA_CLAVE])
        mes_clave = int(clave[_POS_MES_CLAVE])
        anno_clave_2d = int(clave[_POS_ANNO_CLAVE])
        if (
            fecha.day != dia_clave
            or fecha.month != mes_clave
            or (fecha.year % 100) != anno_clave_2d
        ):
            raise ErrorValidacionReglasHacienda(
                _(
                    "[%(doc)s] The date in «FechaEmision» (%(fd)s) does not match the date "
                    "embedded in «Clave» (%(fc)s)."
                )
                % {
                    "doc": tipo,
                    "fd": f"{fecha.day:02d}/{fecha.month:02d}/{fecha.year % 100:02d}",
                    "fc": f"{dia_clave:02d}/{mes_clave:02d}/{anno_clave_2d:02d}",
                }
            )
