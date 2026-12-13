# -*- coding: utf-8 -*-
"""Hacienda CR v4.4 — Numero format by identification type (note 4)."""

from __future__ import annotations

import re

from odoo import _

from ._base_validacion_hacienda_cr import ErrorValidacionReglasHacienda

# Tipo → (regex, English description for translators / UI)
_FORMATOS_NUMERO: dict[str, tuple[re.Pattern, str]] = {
    "01": (re.compile(r"^[1-9]\d{8}$"), "9 digits, no leading zero (physical ID)"),
    "02": (
        re.compile(r"^[A-Za-z0-9]{1,20}$"),
        "1 to 20 alphanumeric characters, no separators (legal entity ID)",
    ),
    "03": (re.compile(r"^[1-9]\d{10,11}$"), "11 or 12 digits, no leading zero (DIMEX)"),
    "04": (re.compile(r"^\d{10}$"), "10 digits (NITE)"),
    "05": (re.compile(r"^[a-zA-Z0-9]{1,20}$"), "up to 20 alphanumeric characters (non-resident foreigner)"),
    "06": (re.compile(r"^[a-zA-Z0-9]{1,20}$"), "up to 20 alphanumeric characters (non-taxpayer)"),
}


def validar_numero_por_tipo_identificacion(
    numero: str,
    tipo_id: str,
    tipo_doc: str,
    prefijo_campo: str = "Emisor",
) -> None:
    """
    Validates ``Numero`` format for the identification ``Tipo`` (Hacienda note 4).

    :param numero: Numero field value.
    :param tipo_id: Tipo field value on the same Identificacion.
    :param tipo_doc: Document type code (FE, FEC, …) for messages.
    :param prefijo_campo: «Emisor» or «Receptor» for error context.
    """
    if not numero:
        raise ErrorValidacionReglasHacienda(
            _("[%(doc)s] «%(prefix)s/Identificacion/Numero» is missing (condition 1: mandatory).")
            % {"doc": tipo_doc, "prefix": prefijo_campo}
        )
    entrada = _FORMATOS_NUMERO.get(tipo_id)
    if entrada is None:
        return
    patron, descripcion = entrada
    if not patron.fullmatch(numero):
        raise ErrorValidacionReglasHacienda(
            _(
                "[%(doc)s] «%(prefix)s/Identificacion/Numero» with type %(tipo)r must match: %(rule)s "
                "(received: %(val)r)."
            )
            % {
                "doc": tipo_doc,
                "prefix": prefijo_campo,
                "tipo": tipo_id,
                "rule": descripcion,
                "val": numero,
            }
        )
