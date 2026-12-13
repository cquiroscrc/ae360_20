# -*- coding: utf-8 -*-
"""Helpers de transporte y constructores de payload (ESC/POS y ZPL).

Sin dependencias externas: solo `socket` de la librería estándar.
"""

import logging
import re
import socket
import unicodedata

from odoo import _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


# === Transporte TCP ============================================================


def enviar_bytes(ip, puerto, datos, timeout=15):
    """Abre un socket a `ip:puerto`, manda `datos` (bytes) y cierra.

    Cualquier fallo se traduce a `UserError` con un mensaje claro en español.
    """
    if not ip:
        raise UserError(_("La impresora no tiene IP configurada."))
    if not isinstance(datos, (bytes, bytearray)):
        raise TypeError("`datos` debe ser bytes (use el builder correspondiente).")

    try:
        with socket.create_connection((ip, int(puerto or 9100)), timeout=int(timeout or 15)) as sock:
            sock.sendall(bytes(datos))
    except ConnectionRefusedError as error:
        raise UserError(
            _("La impresora %(ip)s:%(puerto)s rechazó la conexión.\nVerifique que esté encendida y en red.")
            % {"ip": ip, "puerto": puerto}
        ) from error
    except socket.timeout as error:
        raise UserError(
            _("Tiempo de espera agotado conectando a %(ip)s:%(puerto)s (%(seg)s seg).")
            % {"ip": ip, "puerto": puerto, "seg": timeout}
        ) from error
    except OSError as error:
        raise UserError(
            _("No se pudo enviar a la impresora %(ip)s:%(puerto)s.\nDetalle: %(detalle)s")
            % {"ip": ip, "puerto": puerto, "detalle": str(error) or error.__class__.__name__}
        ) from error
    return len(datos)


def probar_conexion(ip, puerto, timeout=15):
    """Prueba la conexión TCP con la impresora. Devuelve ``(ok, mensaje)``."""
    if not ip:
        return False, _("La impresora no tiene IP configurada.")
    try:
        with socket.create_connection((ip, int(puerto or 9100)), timeout=int(timeout or 15)):
            pass
        return True, _("Conexión OK con %(ip)s:%(puerto)s.") % {"ip": ip, "puerto": puerto}
    except ConnectionRefusedError:
        return False, _(
            "La impresora %(ip)s:%(puerto)s rechazó la conexión.\nVerifique que esté encendida y en red."
        ) % {"ip": ip, "puerto": puerto}
    except socket.timeout:
        return False, _(
            "Tiempo de espera agotado conectando a %(ip)s:%(puerto)s (%(seg)s seg)."
        ) % {"ip": ip, "puerto": puerto, "seg": timeout}
    except OSError as error:
        return False, _(
            "No se pudo conectar a %(ip)s:%(puerto)s.\n%(error)s"
        ) % {"ip": ip, "puerto": puerto, "error": str(error) or error.__class__.__name__}


# === ESC/POS ===================================================================

_ESC = b"\x1b"
_GS = b"\x1d"

INICIAR = _ESC + b"\x40"
ALINEAR = _ESC + b"\x61"
ENFASIS = _ESC + b"\x45"
MODO_IMPRESION = _ESC + b"\x21"
CORTE_TOTAL = _GS + b"\x56\x00"
CORTE_PARCIAL = _GS + b"\x56\x01"
SALTO = b"\x0a"

_TIPOS_BARCODE = {
    "upc_a": 65,
    "upc_e": 66,
    "ean13": 67,
    "ean8": 68,
    "code39": 69,
    "itf": 70,
    "codabar": 71,
    "code93": 72,
    "code128": 73,
}


class ConstructorEscpos:
    """Acumula bytes ESC/POS. Usar ``bytes_resultado`` para obtener el payload."""

    def __init__(self, codepage="iso8859-1"):
        self._buffer = bytearray()
        self._codepage = codepage
        self._n_modo_impresion = 0
        self.inicializar()

    def _agregar(self, datos):
        self._buffer.extend(datos)

    def inicializar(self):
        self._agregar(INICIAR)
        self._n_modo_impresion = 0

    def alinear(self, modo="left"):
        valor = {"left": 0, "center": 1, "right": 2}.get(modo, 0)
        self._agregar(ALINEAR + bytes([valor]))

    def establecer_modo(self, doble_alto=False, doble_ancho=False, enfasis=False):
        n = 0
        if enfasis:
            n |= 0b00001000
        if doble_alto:
            n |= 0b00010000
        if doble_ancho:
            n |= 0b00100000
        self._n_modo_impresion = n
        self._agregar(MODO_IMPRESION + bytes([n]))
        # Muchas térmicas responden a ESC ! (bit énfasis) y no a ESC E; enviar ambos.
        self._agregar(ENFASIS + bytes([1 if n & 0b00001000 else 0]))

    def enfasis(self, activo=True):
        if activo:
            self._n_modo_impresion |= 0b00001000
        else:
            self._n_modo_impresion &= ~0b00001000
        self._agregar(ENFASIS + bytes([1 if activo else 0]))
        self._agregar(MODO_IMPRESION + bytes([self._n_modo_impresion]))

    def texto(self, cadena):
        if not cadena:
            return
        texto_plano = str(cadena)
        texto_normalizado = unicodedata.normalize("NFKD", texto_plano)
        texto_seguro = "".join(
            ch for ch in texto_normalizado if unicodedata.category(ch) != "Mn"
        )
        try:
            self._agregar(texto_seguro.encode(self._codepage, errors="replace"))
        except LookupError:
            self._agregar(texto_seguro.encode("ascii", errors="replace"))

    def linea(self, cadena=""):
        self.texto(cadena)
        self.salto()

    def salto(self, n=1):
        self._agregar(SALTO * max(1, int(n)))

    def cortar(self, tipo="total"):
        if tipo == "parcial":
            self._agregar(CORTE_PARCIAL)
        else:
            self._agregar(CORTE_TOTAL)

    def barcode(self, dato, simbologia="code128", alto=162, ancho_modulo=2, mostrar_texto=True):
        """Añade un código de barras ESC/POS al ticket.

        Formato B: ``GS k m n d1…dn`` — soportado por la mayoría de
        impresoras Epson y compatibles.
        """
        if not dato:
            return
        tipo_code = _TIPOS_BARCODE.get(simbologia)
        if tipo_code is None:
            _logger.warning("ESC/POS: simbología %r no soportada, usando Code128", simbologia)
            tipo_code = 73

        self._agregar(_GS + b"\x68" + bytes([max(1, int(alto))]))
        self._agregar(_GS + b"\x77" + bytes([max(2, min(int(ancho_modulo), 6))]))
        pos = 2 if mostrar_texto else 0
        self._agregar(_GS + b"\x48" + bytes([pos]))

        datos_codificados = dato.encode("ascii", errors="replace")
        n = len(datos_codificados)
        self._agregar(_GS + b"\x6b" + bytes([tipo_code, n]) + datos_codificados)

    def _escpos_gsk_paquete(self, cn, fn, m, datos):
        """Arma GS ( k con pL pH = bytes(cn+fn+m+datos), igual que python-escpos._send_2d_code_data."""
        cuerpo = cn + fn + m + datos
        longitud = len(cuerpo)
        return _GS + b"(" + b"k" + bytes([longitud & 0xFF, longitud >> 8]) + cuerpo

    def codigo_qr(self, texto):
        """QR modelo 2 nativo (GS ( k), alineación centrada y UTF-8 como python-escpos."""
        if not (texto or "").strip():
            return
        texto_limpio = str(texto).strip()
        datos = texto_limpio.encode("utf-8", errors="replace")
        if len(datos) > 2048:
            datos = datos[:2048]
        cn = b"1"
        self.alinear("center")
        self.establecer_modo()
        # Modelo 2 (A + datos 0x32 0x00), igual que python-escpos (qr nativo).
        self._agregar(self._escpos_gsk_paquete(cn, b"A", b"", b"\x32\x00"))
        # Tamaño de celda 4 (python-escpos usa 3 por defecto; 4 mejora lectura sin saturar papel estrecho)
        self._agregar(self._escpos_gsk_paquete(cn, b"C", b"", bytes([4])))
        # Nivel L: 48 + 0 = 0x30 (python-escpos QR_ECLEVEL_L)
        self._agregar(self._escpos_gsk_paquete(cn, b"E", b"", b"\x30"))
        # Almacenar payload (m = 0x30 '0' antes de los datos, como python-escpos)
        self._agregar(self._escpos_gsk_paquete(cn, b"P", b"0", datos))
        # Imprimir
        self._agregar(self._escpos_gsk_paquete(cn, b"Q", b"0", b""))
        self._agregar(SALTO)

    @property
    def bytes_resultado(self):
        return bytes(self._buffer)


# === ZPL =======================================================================

_RE_EAN13 = re.compile(r"^\d{13}$")
_RE_EAN13_SIN_CHECK = re.compile(r"^\d{12}$")
_RE_DIGITOS = re.compile(r"^\d+$")


def _sanear_zpl(valor):
    """Quita caracteres de control ZPL (^ y ~) y recorta."""
    return (valor or "").replace("^", " ").replace("~", " ").strip()


def _checksum_ean13(doce_digitos):
    posiciones_impares = sum(int(c) for c in doce_digitos[::2])
    posiciones_pares = sum(int(c) for c in doce_digitos[1::2])
    total = posiciones_impares + posiciones_pares * 3
    return str((10 - total % 10) % 10)


def _es_ean13_valido(cadena):
    if not cadena:
        return False
    valor = cadena.strip()
    if _RE_EAN13.match(valor):
        return _checksum_ean13(valor[:12]) == valor[12]
    return False


class ConstructorZpl:
    """Construye una colilla ZPL. ``cadena_resultado`` devuelve el string final."""

    def __init__(self, ancho_dots=None, alto_dots=None):
        self._partes = ["^XA"]
        if ancho_dots:
            self._partes.append(f"^PW{int(ancho_dots)}")
        if alto_dots:
            self._partes.append(f"^LL{int(alto_dots)}")
        self._partes.append("^LH0,0")

    def texto(self, x, y, contenido, fuente="0", alto=24, ancho=None):
        cadena = _sanear_zpl(contenido)
        if not cadena:
            return
        if ancho:
            cf = f"^A{fuente}N,{int(alto)},{int(ancho)}"
        else:
            cf = f"^CF{fuente},{int(alto)}"
        self._partes.append(f"{cf}^FO{int(x)},{int(y)}^FD{cadena}^FS")

    def barcode(
        self,
        x,
        y,
        simbologia,
        dato,
        alto=60,
        ancho_modulo=2,
        ratio=3,
        mostrar_texto=True,
        magnificacion=4,
    ):
        """Devuelve la simbología efectivamente impresa (puede haber fallback)."""
        valor = _sanear_zpl(dato)
        if not valor or simbologia == "none":
            return "none"

        simbologia_efectiva = simbologia

        if simbologia == "ean13" and not _es_ean13_valido(valor):
            if _RE_EAN13_SIN_CHECK.match(valor):
                valor = valor + _checksum_ean13(valor)
            elif _RE_DIGITOS.match(valor) and len(valor) >= 12:
                valor = valor[:12]
                valor = valor + _checksum_ean13(valor)
            else:
                _logger.warning("ZPL: dato %r no válido para EAN-13; usando Code 128", dato)
                simbologia_efectiva = "code128"

        if simbologia_efectiva == "code128":
            self._partes.append(f"^BY{int(ancho_modulo)},{int(ratio)},{int(alto)}")
            mostrar = "Y" if mostrar_texto else "N"
            self._partes.append(f"^FO{int(x)},{int(y)}^BCN,{int(alto)},{mostrar},N,N^FD{valor}^FS")
        elif simbologia_efectiva == "ean13":
            mostrar = "Y" if mostrar_texto else "N"
            self._partes.append(f"^FO{int(x)},{int(y)}^BEN,{int(alto)},{mostrar},N^FD{valor}^FS")
        elif simbologia_efectiva == "qr":
            mag = max(1, min(int(magnificacion), 10))
            self._partes.append(f"^FO{int(x)},{int(y)}^BQN,2,{mag}^FDLA,{valor}^FS")
        else:
            return "none"

        return simbologia_efectiva

    @property
    def cadena_resultado(self):
        return "".join(self._partes) + "^XZ"
