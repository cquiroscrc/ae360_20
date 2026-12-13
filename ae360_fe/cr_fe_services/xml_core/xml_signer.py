# -*- coding: utf-8 -*-
"""Firma XML XAdES-EPES (Hacienda CR v4.4) con certificado .p12."""

from __future__ import annotations

import base64

from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, pkcs12

# Política de firma oficial (Anexo 1 — XAdES-EPES). Digest SHA-256 del PDF en CDN Hacienda.
_HACIENDA_CR_SIGNATURE_POLICY_ID = (
    "https://cdn.comprobanteselectronicos.go.cr/xml-schemas/"
    "Resoluci%C3%B3n_General_sobre_disposiciones_t%C3%A9cnicas_comprobantes_electr%C3%B3nicos_para_efectos_tributarios.pdf"
)
_HACIENDA_CR_SIGNATURE_POLICY_DIGEST_SHA256 = "DWxin1xWOeI8OuWQXazh4VjLWAaCLAA954em7DMh0h8="
_C14N_CR = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"


class XMLSigner:
    """Carga p12 y firma el documento con XAdES-EPES (signxml)."""

    def __init__(self, clave_privada_pem: bytes, certificado_pem: bytes) -> None:
        self._clave_pem = clave_privada_pem
        self._cert_pem = certificado_pem

    @classmethod
    def from_p12_bytes(cls, p12_bytes: bytes, pin: str | None) -> XMLSigner:
        pin_limpio = (pin or "").strip()
        if not pin_limpio:
            raise ValueError("Falta el PIN del certificado.")

        pin_candidatos = []
        vistos = set()

        def _agregar(datos: bytes) -> None:
            if not datos or datos in vistos:
                return
            vistos.add(datos)
            pin_candidatos.append(datos)

        _agregar(pin_limpio.encode("utf-8"))
        try:
            _agregar(pin_limpio.encode("latin-1"))
        except UnicodeEncodeError:
            pass
        # Sin UTF-16: OpenSSL/pyo3 hace panic con NUL en el PIN y tumba el proceso.

        ultimo_error = None
        clave_privada = certificado = None
        for pin_bytes in pin_candidatos:
            if not pin_bytes or b"\x00" in pin_bytes:
                continue
            try:
                clave_privada, certificado, _adicional = pkcs12.load_key_and_certificates(
                    p12_bytes,
                    pin_bytes,
                    default_backend(),
                )
                break
            except BaseException as exc:  # noqa: BLE001 — incluye PanicException de pyo3
                ultimo_error = exc
        if clave_privada is None or certificado is None:
            if ultimo_error:
                raise ValueError(
                    "No se pudo abrir el .p12 con el PIN proporcionado. "
                    "Verifique el PIN y, si es correcto, confirme soporte de perfil de cifrado en el servidor."
                ) from ultimo_error
            raise ValueError("No se pudo leer la clave o el certificado del archivo p12.")
        clave_pem = clave_privada.private_bytes(
            Encoding.PEM,
            PrivateFormat.PKCS8,
            NoEncryption(),
        )
        cert_pem = certificado.public_bytes(Encoding.PEM)
        return cls(clave_pem, cert_pem)

    def firmar(self, xml_bytes: bytes) -> bytes:
        try:
            from lxml import etree
            from signxml import methods
            from signxml.algorithms import DigestAlgorithm
            from signxml.xades import XAdESSignaturePolicy, XAdESSigner
        except ImportError as exc:
            raise ImportError(
                "Instale los paquetes Python 'signxml' y 'lxml' en el entorno de Odoo "
                "(declarados en external_dependencies del módulo ae360_fe)."
            ) from exc

        politica = XAdESSignaturePolicy(
            Identifier=_HACIENDA_CR_SIGNATURE_POLICY_ID,
            Description="Politica de firma para comprobantes electronicos de Costa Rica",
            DigestMethod=DigestAlgorithm.SHA256,
            DigestValue=_HACIENDA_CR_SIGNATURE_POLICY_DIGEST_SHA256,
        )
        raiz = etree.fromstring(xml_bytes)
        firmador = XAdESSigner(
            method=methods.enveloped,
            signature_algorithm="rsa-sha256",
            digest_algorithm="sha256",
            c14n_algorithm=_C14N_CR,
            signature_policy=politica,
            claimed_roles=["Emisor"],
        )
        firmado = firmador.sign(raiz, key=self._clave_pem, cert=self._cert_pem)
        return etree.tostring(
            firmado,
            xml_declaration=True,
            encoding="UTF-8",
            pretty_print=False,
        )

    @staticmethod
    def a_base64(xml_bytes: bytes) -> str:
        return base64.b64encode(xml_bytes).decode("ascii")
