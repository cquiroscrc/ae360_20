# -*- coding: utf-8 -*-
"""Generación de consecutivo (20) y clave numérica (50) según estructura Hacienda CR v4.4."""

from __future__ import annotations

import re
import secrets
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

_ZONA_CR = ZoneInfo("America/Costa_Rica")


_RE_NO_ALFANUMERICO = re.compile(r"[^0-9A-Za-z]")


def _solo_digitos(valor: str) -> str:
    return re.sub(r"[^0-9]", "", valor or "")


def identificacion_sin_separadores(valor: str) -> str:
    """Quita guiones y espacios y deja letras y dígitos, en mayúsculas."""
    return _RE_NO_ALFANUMERICO.sub("", valor or "").upper()


def numero_identificacion_para_comprobante(valor: str, tipo_cedula: str | None) -> str:
    """Número de identificación para XML y API.

    La cédula jurídica (tipo 02) admite letras, según la actualización de los
    Anexos v4.4. Se quitan guiones y espacios. El resto de tipos sigue en dígitos.
    """
    tipo = (tipo_cedula or "").strip()[:2]
    if tipo == "02":
        return identificacion_sin_separadores(valor)[:20]
    return _solo_digitos(valor)


def normalizar_cedula_para_clave(numero_identificacion: str, tipo_cedula: str | None) -> str:
    """
    Ajusta la identificación a 12 caracteres para la clave (Nota 4.1 Anexos v4.4).

    En cédula jurídica se conservan las letras y se rellena con ceros a la izquierda.
    """
    tipo = (tipo_cedula or "02").strip()
    if tipo == "02":
        nucleo = numero_identificacion_para_comprobante(numero_identificacion, "02")
        return ("00" + nucleo)[-12:]
    solo = _solo_digitos(numero_identificacion)
    if tipo == "01":
        nucleo = solo[-9:] if len(solo) >= 9 else solo
        return ("000" + nucleo)[-12:]
    if tipo == "04":
        return ("00" + solo)[-12:]
    if tipo == "03":
        return ("0" + solo)[-12:]
    return solo.zfill(12)[-12:]


def armar_consecutivo(
    sucursal: int,
    terminal: int,
    tipo_comprobante: str,
    numero_secuencial: int,
) -> str:
    """20 dígitos: sucursal(3) + terminal(5) + tipo(2) + consecutivo(10)."""
    tipo = (tipo_comprobante or "").strip().zfill(2)[-2:]
    return (
        f"{int(sucursal):03d}"
        f"{int(terminal):05d}"
        f"{tipo}"
        f"{int(numero_secuencial):010d}"
    )


def formatear_consecutivo_visual(consecutivo: str) -> str:
    """Separa el consecutivo de 20 dígitos: SSS-TTTTT-TT-NNNNNNNNNN."""
    texto = (consecutivo or "").strip()
    if len(texto) != 20 or not texto.isdigit():
        return texto
    return f"{texto[:3]}-{texto[3:8]}-{texto[8:10]}-{texto[10:20]}"


def generar_codigo_seguridad() -> str:
    """8 dígitos — valor aleatorio criptográfico (obligado tributario)."""
    return f"{secrets.randbelow(10**8):08d}"


class KeyGenerator:
    """Clave y consecutivo para comprobantes y mensajes receptor."""

    def generar(
        self,
        cedula_emisor: str,
        tipo_comprobante: str,
        numero_secuencial: int,
        fecha: datetime | None = None,
        *,
        sucursal: int = 1,
        terminal: int = 1,
        tipo_cedula_emisor: str | None = "02",
        situacion: str = "1",
        codigo_seguridad: str | None = None,
    ) -> tuple[str, str]:
        """
        Devuelve (clave_50, consecutivo_20).

        ``fecha`` puede ser naive (se asume UTC) o con zona; para la clave se usa fecha CR.
        """
        if fecha is None:
            momento_cr = datetime.now(_ZONA_CR)
        else:
            if fecha.tzinfo is None:
                momento_cr = fecha.replace(tzinfo=timezone.utc).astimezone(_ZONA_CR)
            else:
                momento_cr = fecha.astimezone(_ZONA_CR)

        consecutivo = armar_consecutivo(
            sucursal, terminal, tipo_comprobante, int(numero_secuencial)
        )
        cedula12 = normalizar_cedula_para_clave(cedula_emisor, tipo_cedula_emisor)
        dia = f"{momento_cr.day:02d}"
        mes = f"{momento_cr.month:02d}"
        anno = f"{momento_cr.year % 100:02d}"
        seg = (codigo_seguridad or generar_codigo_seguridad())[-8:].zfill(8)
        situacion_dig = (situacion or "1")[:1]
        base42 = f"506{dia}{mes}{anno}{cedula12}{consecutivo}{situacion_dig}"
        if len(base42) != 42:
            raise ValueError(f"Base clave inválida (len={len(base42)}): {base42!r}")
        clave = base42 + seg
        if len(clave) != 50:
            raise ValueError(f"Clave inválida (len={len(clave)})")
        return clave, consecutivo

    @staticmethod
    def describir_clave(clave: str) -> dict[str, Any]:
        if not clave or len(clave) != 50:
            raise ValueError("La clave debe tener 50 caracteres.")
        return {"consecutivo": clave[21:41]}

    @staticmethod
    def describir_consecutivo(consecutivo: str) -> dict[str, Any]:
        if not consecutivo or len(consecutivo) != 20 or not consecutivo.isdigit():
            raise ValueError("El consecutivo debe tener 20 dígitos.")
        return {"tipo": consecutivo[8:10]}
