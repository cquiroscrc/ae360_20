# -*- coding: utf-8 -*-
"""Configuración FE por compañía (campos referenciados por ajustes y vistas)."""

import base64
import binascii
import logging
from datetime import datetime, timezone

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .l10n_cr_ubicacion import (
    codigo_xml_canton_cr,
    codigo_xml_distrito_cr,
    codigo_xml_provincia_cr,
)

_logger = logging.getLogger(__name__)
_L10N_CR_FE_PIN_LEN_MIN = 4
_L10N_CR_FE_PIN_LEN_MAX = 64
_L10N_CR_FE_SITUACIONES_CLAVE = [
    ("1", "Normal"),
    ("2", "Contingencia"),
    ("3", "Sin internet"),
]

_L10N_CR_UBICACION_M2O_FIELDS = frozenset(
    {
        "l10n_cr_ubicacion_provincia_id",
        "l10n_cr_ubicacion_canton_id",
        "l10n_cr_ubicacion_distrito_id",
        "l10n_cr_barrio_id",
    }
)


class ResCompany(models.Model):
    _inherit = "res.company"

    @api.model_create_multi
    def create(self, vals_list):
        companies = super().create(vals_list)
        # Sucursal/caja default y consecutivos FE 01–09 al crear (misma lógica que post_init).
        if not self.env.context.get("ae360_skip_fe_secuencias"):
            try:
                companies._l10n_cr_fe_asegurar_secuencias_basicas()
            except Exception:  # noqa: BLE001
                _logger.exception(
                    "ae360_fe: no se pudieron crear sucursales, cajas o secuencias FE al crear compañía."
                )
        return companies

    def write(self, vals):
        res = super().write(vals)
        if self.env.context.get("ae360_skip_sync_l10n_cr_codigos_xml"):
            return res
        if _L10N_CR_UBICACION_M2O_FIELDS.intersection(vals):
            for company in self:
                company.with_context(ae360_skip_sync_l10n_cr_codigos_xml=True)._sync_l10n_cr_codigos_xml_desde_ubicacion_catalogo()
        return res

    def _sync_l10n_cr_codigos_xml_desde_ubicacion_catalogo(self):
        """Rellena los códigos territoriales del XML desde el catálogo M2o (Hacienda)."""
        for company in self:
            provincia = company.l10n_cr_ubicacion_provincia_id
            canton = company.l10n_cr_ubicacion_canton_id
            distrito = company.l10n_cr_ubicacion_distrito_id
            barrio = company.l10n_cr_barrio_id
            company.with_context(ae360_skip_sync_l10n_cr_codigos_xml=True).write(
                {
                    "l10n_cr_provincia": codigo_xml_provincia_cr(
                        provincia.codigo if provincia else "1"
                    ),
                    "l10n_cr_canton": codigo_xml_canton_cr(
                        canton.codigo if canton else "01"
                    ),
                    "l10n_cr_distrito": codigo_xml_distrito_cr(
                        distrito.codigo if distrito else "01"
                    ),
                    "l10n_cr_barrio": (barrio.codigo or "").strip() if barrio else "",
                }
            )

    @api.model
    def _selection_l10n_cr_fe_cedula_tipo(self):
        return self.env["l10n_cr.codigo_catalogo_fe"].tuplas_selection_por_clave_familia(
            "tipo_identificacion_cr"
        )

    l10n_cr_fe_habilitado = fields.Boolean(
        string="Enviar comprobantes a Hacienda",
        default=False,
        help=(
            "Interruptor principal: al activarlo se espera configurar ATV y certificado. "
            "Al desactivarlo se ocultan credenciales, certificado y ubicación del emisor en el panel AE360 FE."
        ),
    )
    l10n_cr_fe_cedula_tipo = fields.Selection(
        selection="_selection_l10n_cr_fe_cedula_tipo",
        string="Tipo de cédula",
        default="02",
        help="Catálogo en Odoo: «Códigos catálogo FE» → familia tipo_identificacion_cr.",
    )
    l10n_cr_fe_actividad_id = fields.Many2one(
        "l10n_cr.ciiu.correspondencia",
        string="Actividad económica (catálogo)",
        domain="[('active', '=', True)]",
        help="Correspondencia oficial ATV CIIU3 / TRIBU-CR CIIU4 (Hacienda).",
    )
    l10n_cr_fe_actividad = fields.Char(
        string="Código actividad TRIBU (FE)",
        compute="_compute_l10n_cr_fe_actividad_codigo",
        inverse="_inverse_l10n_cr_fe_actividad_codigo",
        store=True,
        help="Subclase TRIBU-CR inscrita en el RUT (p. ej. 4530.0) para CodigoActividadEmisor.",
    )
    l10n_cr_ciiu_codigo_atv = fields.Char(
        related="l10n_cr_fe_actividad_id.codigo_atv",
        string="Código ATV (CIIU3)",
        readonly=True,
    )
    l10n_cr_ciiu_nombre_atv = fields.Char(
        related="l10n_cr_fe_actividad_id.nombre_atv",
        string="Nombre ATV",
        readonly=True,
    )
    l10n_cr_ciiu_codigo_subclase = fields.Char(
        related="l10n_cr_fe_actividad_id.codigo_subclase_tribu",
        string="Subclase TRIBU-CR",
        readonly=True,
    )
    l10n_cr_ciiu_nombre_subclase = fields.Char(
        related="l10n_cr_fe_actividad_id.nombre_subclase_tribu",
        string="Nombre subclase TRIBU-CR",
        readonly=True,
    )
    l10n_cr_ciiu_especialidad = fields.Char(
        related="l10n_cr_fe_actividad_id.especialidad_tribu",
        string="Especialidad TRIBU-CR",
        readonly=True,
    )

    @api.depends("l10n_cr_fe_actividad_id", "l10n_cr_fe_actividad_id.codigo_subclase_tribu")
    def _compute_l10n_cr_fe_actividad_codigo(self):
        for empresa in self:
            empresa.l10n_cr_fe_actividad = (
                empresa.l10n_cr_fe_actividad_id.codigo_subclase_tribu or ""
            )

    def _inverse_l10n_cr_fe_actividad_codigo(self):
        Catalogo = self.env["l10n_cr.ciiu.correspondencia"]
        for empresa in self:
            codigo = (empresa.l10n_cr_fe_actividad or "").strip()
            if not codigo:
                empresa.l10n_cr_fe_actividad_id = False
                continue
            registro_actual = empresa.l10n_cr_fe_actividad_id
            if registro_actual and codigo in {
                (registro_actual.codigo_atv or "").strip(),
                (registro_actual.codigo_subclase_tribu or "").strip(),
                (registro_actual.codigo_ciiu4 or "").strip(),
            }:
                continue
            por_atv = Catalogo.search([("codigo_atv", "=", codigo)], limit=1)
            if por_atv:
                empresa.l10n_cr_fe_actividad_id = por_atv
                continue
            por_subclase = Catalogo.search([("codigo_subclase_tribu", "=", codigo)])
            if len(por_subclase) == 1:
                empresa.l10n_cr_fe_actividad_id = por_subclase
                continue
            por_ciiu4 = Catalogo.search([("codigo_ciiu4", "=", codigo)], limit=1)
            empresa.l10n_cr_fe_actividad_id = por_ciiu4

    def l10n_cr_fe_codigo_actividad_emisor_xml(self):
        """Subclase TRIBU-CR para «CodigoActividadEmisor» (p. ej. 4530.0, inscrita en RUT)."""
        self.ensure_one()
        registro = self.l10n_cr_fe_actividad_id
        if registro:
            subclase = (registro.codigo_subclase_tribu or "").strip()
            if subclase:
                return subclase
        return (self.l10n_cr_fe_actividad or "").strip()


    l10n_cr_fe_ambiente = fields.Selection(
        [
            ("staging", "Staging (pruebas)"),
            ("produccion", "Producción"),
        ],
        string="Ambiente Hacienda",
        default="staging",
    )
    l10n_cr_fe_usuario_atv = fields.Char(
        string="Usuario ATV",
        help="Correo electrónico registrado en ATV (Administración Tributaria Virtual).",
    )
    l10n_cr_fe_contrasena_atv = fields.Char(
        string="Contraseña ATV",
        groups="base.group_system",
        help="Contraseña de acceso a ATV. Solo visible para administradores del sistema.",
    )
    l10n_cr_fe_waf_cookie = fields.Text(
        string="Cookie WAF (opcional)",
        groups="base.group_system",
        help=(
            "Encabezado Cookie completo copiado del navegador (DevTools → Red → copiar encabezados) "
            "cuando el WAF exige cookies de sesión además del User-Agent. Caduca; hay que renovarlo."
        ),
    )
    l10n_cr_fe_certificado = fields.Binary(
        string="Certificado p12",
        groups="base.group_system",
        help="Certificado digital en formato .p12 emitido por MICITT o BCCR.",
    )
    l10n_cr_fe_certificado_fname = fields.Char(string="Nombre del certificado")
    l10n_cr_fe_pin_certificado = fields.Char(
        string="PIN del certificado",
        groups="base.group_system",
        help="PIN / contraseña del archivo .p12.",
    )
    l10n_cr_fe_cert_vencimiento = fields.Date(
        string="Vencimiento del certificado",
        compute="_compute_l10n_cr_fe_certificado_info",
        store=True,
    )
    l10n_cr_fe_cert_subject = fields.Char(
        string="Sujeto del certificado",
        compute="_compute_l10n_cr_fe_certificado_info",
        store=True,
    )

    l10n_cr_provincia = fields.Char(string="Código provincia", default="1")
    l10n_cr_canton = fields.Char(string="Código cantón", default="01")
    l10n_cr_distrito = fields.Char(string="Código distrito", default="01")
    l10n_cr_barrio = fields.Char(string="Código barrio")

    l10n_cr_ubicacion_provincia_id = fields.Many2one(
        "l10n_cr.ubicacion.provincia",
        string="Provincia (catálogo)",
    )
    l10n_cr_ubicacion_canton_id = fields.Many2one(
        "l10n_cr.ubicacion.canton",
        string="Cantón (catálogo)",
    )
    l10n_cr_ubicacion_distrito_id = fields.Many2one(
        "l10n_cr.ubicacion.distrito",
        string="Distrito (catálogo)",
    )
    l10n_cr_barrio_id = fields.Many2one(
        "l10n_cr.ubicacion.barrio",
        string="Barrio (catálogo)",
    )

    l10n_cr_fe_timeout = fields.Integer(
        string="Timeout conexión (seg)",
        default=10,
    )
    l10n_cr_fe_max_reintentos = fields.Integer(
        string="Reintentos antes de contingencia",
        default=3,
    )
    l10n_cr_fe_sucursal_id = fields.Many2one(
        comodel_name="l10n_cr.fe.sucursal",
        string="Sucursal FE predeterminada",
        help="Sucursal Hacienda usada por defecto en comprobantes de esta compañía.",
    )
    l10n_cr_fe_caja_id = fields.Many2one(
        comodel_name="l10n_cr.fe.caja",
        string="Caja FE predeterminada",
        domain="[('sucursal_id', '=', l10n_cr_fe_sucursal_id)]",
        help="Caja/terminal Hacienda usada por defecto en comprobantes de esta compañía.",
    )
    l10n_cr_fe_sucursal = fields.Integer(
        string="Número de sucursal",
        related="l10n_cr_fe_sucursal_id.numero",
        store=True,
        readonly=True,
    )
    l10n_cr_fe_terminal = fields.Integer(
        string="Número de terminal",
        related="l10n_cr_fe_caja_id.numero",
        store=True,
        readonly=True,
    )

    @api.constrains("l10n_cr_fe_sucursal_id", "l10n_cr_fe_caja_id")
    def _check_l10n_cr_fe_caja_de_sucursal(self):
        for company in self:
            caja = company.l10n_cr_fe_caja_id
            sucursal = company.l10n_cr_fe_sucursal_id
            if caja and sucursal and caja.sucursal_id != sucursal:
                raise ValidationError(
                    _("La caja FE predeterminada debe pertenecer a la sucursal predeterminada.")
                )

    l10n_cr_fe_situacion_comprobante_global = fields.Selection(
        selection=[("", "Sin forzar (usar factura)") ] + _L10N_CR_FE_SITUACIONES_CLAVE,
        string="Situación global del comprobante FE",
        default="",
        help=(
            "Define la situación para generar la clave FE (posición 42). "
            "Si se fija en 2 o 3, la factura tomará ese valor y quedará bloqueada para edición."
        ),
    )
    l10n_cr_fe_validar_xml_xsd = fields.Boolean(
        string="Validar XML contra XSD v4.4 antes de enviar",
        default=True,
        help=(
            "Si está activo, tras firmar se valida el XML (p. ej. MensajeReceptor con su ds:Signature) "
            "contra los esquemas descargados con «Sincronizar XSD v4.4», antes de llamar a la API. "
            "En recepción, si hay XSD en disco, también se valida el comprobante recibido. "
            "Si faltan los archivos en el servidor, se indica ejecutar la sincronización XSD."
        ),
    )
    l10n_cr_fe_cron_emision_intervalo_min = fields.Integer(
        string="Intervalo cron emisión automática (min)",
        default=15,
        help="Cada cuántos minutos el planificador busca ventas pagadas sin envío a Hacienda.",
    )
    l10n_cr_fe_cron_emision_lote = fields.Integer(
        string="Máximo comprobantes por ejecución del cron",
        default=10,
        help="Límite de facturas a procesar en cada pasada del planificador (evita picos de carga).",
    )
    l10n_cr_fe_correo_auto_tras_emision = fields.Boolean(
        string="Enviar correo al cliente tras emisión FE",
        default=True,
        help="Encola el envío por correo (PDF y XML) cuando la emisión a Hacienda termina con éxito.",
    )
    l10n_cr_fe_correo_intervalo_seg = fields.Integer(
        string="Segundos entre correos FE",
        default=45,
        help="Pausa mínima entre correos automáticos para reducir bloqueos del servidor SMTP.",
    )

    def _l10n_cr_fe_sincronizar_cron_emision(self):
        """Aplica intervalo del cron de emisión según la compañía activa."""
        self.ensure_one()
        cron = self.env.ref(
            "ae360_fe.cron_fe_emitir_ventas_pagadas_pendientes",
            raise_if_not_found=False,
        )
        if not cron:
            return
        minutos = max(5, min(int(self.l10n_cr_fe_cron_emision_intervalo_min or 15), 1440))
        cron.sudo().write({"interval_number": minutos, "interval_type": "minutes"})

    def _l10n_cr_fe_certificado_raw_para_crypto(self):
        """Bytes DER del .p12 listos para ``cryptography`` (nunca placeholder ``bin_size``).

        Los campos ``fields.Binary`` con ``attachment=True`` exponen ``ir.attachment.datas`` en
        Base64. Si se interpretan esos bytes como PKCS#12 DER (p. ej. cabecera ``30304830`` =
        «00H0» en ASCII), ``pkcs12.load`` falla con «Could not deserialize PKCS12 data» aunque
        el archivo en filestore sea correcto.
        """
        self.ensure_one()
        valor = self.sudo().with_context(bin_size=False).l10n_cr_fe_certificado
        return self._l10n_cr_fe_certificado_bytes_desde_valor_odoo(valor)

    @api.model
    def _l10n_cr_fe_certificado_bytes_desde_valor_odoo(self, valor):
        """Normaliza el valor leído/escrito del Binary de Odoo a bytes DER del .p12."""
        if not valor:
            return b""
        if isinstance(valor, memoryview):
            valor = valor.tobytes()
        if isinstance(valor, bytearray):
            valor = bytes(valor)
        if isinstance(valor, str):
            try:
                return base64.b64decode(valor.strip(), validate=True)
            except (binascii.Error, ValueError):
                return valor.encode("latin-1")
        if not isinstance(valor, bytes):
            return b""
        if self._l10n_cr_fe_certificado_parece_der_pkcs12(valor):
            return valor
        try:
            decoded = base64.b64decode(valor, validate=True)
        except (binascii.Error, ValueError):
            try:
                decoded = base64.b64decode(valor, validate=False)
            except (binascii.Error, ValueError):
                decoded = b""
        if decoded and self._l10n_cr_fe_certificado_parece_der_pkcs12(decoded):
            return decoded
        return decoded or valor

    def _l10n_cr_fe_certificado_tamano_bytes(self):
        """Tamaño del binario guardado (0 si no hay archivo o solo placeholder bin_size)."""
        self.ensure_one()
        raw = self._l10n_cr_fe_certificado_raw_para_crypto()
        if not raw:
            return 0
        if isinstance(raw, memoryview):
            return len(raw.tobytes())
        if isinstance(raw, (bytes, bytearray)):
            return len(raw)
        return len(str(raw).encode("utf-8", errors="ignore"))

    @staticmethod
    def _l10n_cr_fe_certificado_parece_der_pkcs12(datos):
        """True si los bytes parecen PKCS#12 DER (SEQUENCE 0x30 + longitud ASN.1, no Base64 ASCII)."""
        if not datos:
            return False
        if isinstance(datos, memoryview):
            datos = datos.tobytes()
        if isinstance(datos, bytearray):
            datos = bytes(datos)
        return (
            isinstance(datos, bytes)
            and len(datos) >= 4
            and datos[0] == 0x30
            and datos[1] in (0x81, 0x82, 0x83, 0x84)
        )

    @staticmethod
    def _l10n_cr_fe_certificado_parece_placeholder_bin_size(contenido):
        """Detecta el valor sustituto de tamaño que devuelve Odoo con ``bin_size`` (no es PKCS#12)."""
        if contenido in (False, None, ""):
            return False
        if isinstance(contenido, memoryview):
            contenido = contenido.tobytes()
        if isinstance(contenido, bytearray):
            contenido = bytes(contenido)
        if not isinstance(contenido, bytes):
            return False
        if len(contenido) > 96:
            return False
        if len(contenido) >= 2 and contenido[0] == 0x30:
            return False
        bajo = contenido.lower()
        return any(
            m in bajo
            for m in (b" kb", b" mb", b" gb", b" tb", b"bytes", b"kib", b"mib", b"gib")
        )

    @api.model
    def _l10n_cr_fe_certificado_p12_bytes(self, contenido):
        """Obtiene bytes PKCS#12 desde el valor del campo Binary (Odoo puede devolver bytes crudos o texto Base64).

        El panel FE guarda el .p12 decodificado (bytes) en ``l10n_cr_fe_certificado``; si se vuelve a aplicar
        ``base64.b64decode`` sobre esos bytes, el archivo queda corrupto y OpenSSL responde
        «Could not deserialize PKCS12 data» aunque el .p12 sea válido en Windows.
        """
        candidatos = self._l10n_cr_fe_certificado_p12_candidatos(contenido)
        if not candidatos:
            return b""
        for datos in candidatos:
            if self._l10n_cr_fe_certificado_parece_der_pkcs12(datos):
                return datos
        return candidatos[0]

    @api.model
    def _l10n_cr_fe_certificado_p12_candidatos(self, contenido):
        """Variantes de bytes a probar al abrir el PKCS#12 (evita doble Base64 y placeholders ``bin_size``)."""
        if contenido in (False, None, ""):
            return []
        if isinstance(contenido, memoryview):
            contenido = contenido.tobytes()
        if isinstance(contenido, bytearray):
            contenido = bytes(contenido)
        if self._l10n_cr_fe_certificado_parece_placeholder_bin_size(contenido):
            _logger.warning(
                "ae360_fe: lectura de l10n_cr_fe_certificado con bin_size (placeholder de tamaño); "
                "use with_context(bin_size=False) o _l10n_cr_fe_certificado_raw_para_crypto()."
            )
            return []

        vistos: set[bytes] = set()
        candidatos: list[bytes] = []

        def _agregar(datos: bytes) -> None:
            if not datos or datos in vistos:
                return
            vistos.add(datos)
            candidatos.append(datos)

        if isinstance(contenido, str):
            s = contenido.strip()
            if not s:
                return []
            try:
                _agregar(base64.b64decode(s, validate=True))
            except (binascii.Error, ValueError):
                _agregar(s.encode("latin-1"))
            return candidatos

        if isinstance(contenido, bytes):
            buf = contenido.strip()
            if not buf:
                return []
            contenido_der = self._l10n_cr_fe_certificado_bytes_desde_valor_odoo(buf)
            if contenido_der:
                _agregar(contenido_der)
            if contenido_der and self._l10n_cr_fe_certificado_parece_der_pkcs12(contenido_der):
                return candidatos
            _agregar(buf)
            if self._l10n_cr_fe_certificado_parece_der_pkcs12(buf):
                return candidatos
            try:
                _agregar(base64.b64decode(buf, validate=True))
            except (binascii.Error, ValueError):
                pass
            try:
                _agregar(base64.b64decode(buf, validate=False))
            except (binascii.Error, ValueError):
                pass
            return candidatos

        try:
            _agregar(base64.b64decode(contenido, validate=True))
        except (binascii.Error, ValueError, TypeError):
            pass
        return candidatos

    @api.model
    def _l10n_cr_fe_normalizar_certificado_binario(self, contenido):
        """Devuelve la mejor variante DER del .p12 para persistir en el Binary."""
        candidatos = self._l10n_cr_fe_certificado_p12_candidatos(contenido)
        if not candidatos:
            return b""
        for datos in candidatos:
            if self._l10n_cr_fe_certificado_parece_der_pkcs12(datos):
                return datos
        return candidatos[0]

    @api.model
    def _l10n_cr_fe_pin_pkcs12_candidatos(self, pin_texto):
        """Devuelve variantes de bytes de PIN para abrir PKCS#12 (compatibilidad histórica).

        - Soporta PINs largos (incluye 14 caracteres sin recortes).
        - Intenta UTF-8 primero y variantes de respaldo para ciertos .p12 legacy.
        """
        pin_limpio = (pin_texto or "").strip()
        if not pin_limpio:
            raise ValueError(_("Falta el PIN del certificado."))
        if len(pin_limpio) < _L10N_CR_FE_PIN_LEN_MIN:
            raise ValueError(
                _(
                    "El PIN del certificado es demasiado corto (mínimo %(min)s caracteres)."
                )
                % {"min": _L10N_CR_FE_PIN_LEN_MIN}
            )
        if len(pin_limpio) > _L10N_CR_FE_PIN_LEN_MAX:
            raise ValueError(
                _(
                    "El PIN del certificado excede el máximo admitido (%(max)s caracteres)."
                )
                % {"max": _L10N_CR_FE_PIN_LEN_MAX}
            )

        candidatos = []
        vistos = set()

        def _agregar(datos):
            if not datos or datos in vistos:
                return
            vistos.add(datos)
            candidatos.append(datos)

        _agregar(pin_limpio.encode("utf-8"))
        try:
            _agregar(pin_limpio.encode("latin-1"))
        except UnicodeEncodeError:
            pass
        # No usar UTF-16: cryptography/OpenSSL (pyo3) hace panic con NulError al ver
        # bytes 0x00 en el PIN y tumba el worker → ConnectionLostError en el navegador.
        return candidatos

    @api.model
    def _l10n_cr_fe_pkcs12_load(self, contenido, pin_texto, solo_pin_utf8=False):
        """Abre el PKCS#12 probando candidatos de bytes/PIN.

        Con *solo_pin_utf8* (p. ej. al guardar desde el panel) se evita variantes extra.
        """
        from cryptography.hazmat.backends import default_backend
        from cryptography.hazmat.primitives.serialization import pkcs12

        pin_candidatos = self._l10n_cr_fe_pin_pkcs12_candidatos(pin_texto)
        if solo_pin_utf8 and pin_candidatos:
            pin_candidatos = pin_candidatos[:1]
        # Seguridad: OpenSSL no tolera NUL en el PIN (p. ej. UTF-16).
        pin_candidatos = [p for p in pin_candidatos if p and b"\x00" not in p]
        candidatos = self._l10n_cr_fe_certificado_p12_candidatos(contenido)
        if not candidatos:
            raise ValueError(_("El archivo .p12 está vacío o no se pudo interpretar."))
        candidatos_der = [c for c in candidatos if self._l10n_cr_fe_certificado_parece_der_pkcs12(c)]
        if not candidatos_der:
            raise ValueError(
                _(
                    "El certificado guardado no tiene formato .p12 válido (los datos en base de datos "
                    "pueden haberse corrompido al guardarse). Vuelva a subir el archivo .p12 original."
                )
            )
        candidatos = candidatos_der
        ultimo_error: BaseException | None = None
        for datos in candidatos:
            for pin_bytes in pin_candidatos:
                try:
                    return pkcs12.load_key_and_certificates(
                        datos,
                        pin_bytes,
                        default_backend(),
                    )
                except BaseException as exc:  # noqa: BLE001 — incluye PanicException de pyo3
                    ultimo_error = exc
                    if type(exc).__name__ == "PanicException":
                        _logger.warning(
                            "ae360_fe: OpenSSL/pyo3 panic al abrir PKCS#12 (PIN encoding); se omite el intento."
                        )
                        continue
        if ultimo_error is not None:
            raise ultimo_error
        raise ValueError(_("El archivo .p12 está vacío o no se pudo interpretar."))

    @api.model
    def _l10n_cr_fe_metadata_certificado_p12(self, contenido_p12_b64, pin_texto, solo_pin_utf8=False):
        """Lee metadatos del .p12 sin persistir el PIN (reutilizable desde compute y RPC)."""
        resultado = {
            "ok": False,
            "asunto": "",
            "emisor": "",
            "vencimiento": False,
            "numero_serie": "",
            "mensaje_error": "",
        }
        pin_limpio = (pin_texto or "").strip()
        if not contenido_p12_b64 or not pin_limpio:
            resultado["mensaje_error"] = _("Faltan el archivo .p12 o el PIN.")
            return resultado
        candidatos = self._l10n_cr_fe_certificado_p12_candidatos(contenido_p12_b64)
        if not any(self._l10n_cr_fe_certificado_parece_der_pkcs12(c) for c in candidatos):
            resultado["mensaje_error"] = _(
                "El certificado guardado no tiene formato .p12 válido (los datos en base de datos "
                "pueden haberse corrompido al guardarse). Vuelva a subir el archivo .p12 original."
            )
            return resultado
        try:
            clave_privada, certificado, _cadenas_adicionales = self._l10n_cr_fe_pkcs12_load(
                contenido_p12_b64,
                pin_limpio,
                solo_pin_utf8=solo_pin_utf8,
            )
            del clave_privada
            del _cadenas_adicionales
            if certificado is None:
                resultado["mensaje_error"] = _("El .p12 no contiene un certificado X.509 reconocible.")
                return resultado
            resultado["ok"] = True
            resultado["asunto"] = certificado.subject.rfc4514_string()
            resultado["emisor"] = certificado.issuer.rfc4514_string()
            if certificado.serial_number is not None:
                resultado["numero_serie"] = format(certificado.serial_number, "X")
            hasta = getattr(certificado, "not_valid_after_utc", None) or getattr(
                certificado, "not_valid_after", None
            )
            if hasta is not None:
                if getattr(hasta, "tzinfo", None) is not None:
                    resultado["vencimiento"] = hasta.astimezone(timezone.utc).date()
                else:
                    resultado["vencimiento"] = hasta.date()
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            if (
                "Could not deserialize PKCS12" in msg
                or "Invalid password" in msg
                or "UnsupportedAlgorithm" in msg
                or "unsupported" in msg.lower()
            ):
                resultado["mensaje_error"] = _(
                    "No se pudo abrir el .p12. Compruebe el PIN; si el PIN es correcto, vuelva a subir el archivo "
                    "(el dato no debe alterarse al guardarse). Si persiste, puede tratarse de un perfil de cifrado "
                    "más reciente (por ejemplo AES-256) no soportado por la versión actual de cryptography/OpenSSL "
                    "en este servidor. Detalle: %s"
                ) % msg
            else:
                resultado["mensaje_error"] = msg
        return resultado

    def l10n_cr_fe_obtener_metadatos_p12_con_pin(self, pin_temporal):
        """Metadatos del certificado cargado usando un PIN en claro (no se almacena)."""
        self.ensure_one()
        return self.env["res.company"]._l10n_cr_fe_metadata_certificado_p12(
            self._l10n_cr_fe_certificado_raw_para_crypto(),
            pin_temporal,
        )

    @api.depends("l10n_cr_fe_certificado", "l10n_cr_fe_pin_certificado")
    def _compute_l10n_cr_fe_certificado_info(self):
        for empresa in self:
            cert_raw = empresa._l10n_cr_fe_certificado_raw_para_crypto()
            if not cert_raw or not empresa.l10n_cr_fe_pin_certificado:
                empresa.l10n_cr_fe_cert_vencimiento = False
                empresa.l10n_cr_fe_cert_subject = ""
                continue
            metadatos = self.env["res.company"]._l10n_cr_fe_metadata_certificado_p12(
                cert_raw,
                empresa.l10n_cr_fe_pin_certificado or "",
            )
            if metadatos["ok"]:
                empresa.l10n_cr_fe_cert_subject = metadatos["asunto"]
                empresa.l10n_cr_fe_cert_vencimiento = metadatos["vencimiento"] or False
            else:
                empresa.l10n_cr_fe_cert_subject = (
                    f"Error: {metadatos['mensaje_error']}" if metadatos["mensaje_error"] else ""
                )
                empresa.l10n_cr_fe_cert_vencimiento = False

    # Tipos de comprobante FE CR habituales (consecutivo Hacienda).
    _L10N_CR_FE_TIPOS_SECUENCIA = (
        "01",
        "02",
        "03",
        "04",
        "05",
        "06",
        "07",
        "08",
        "09",
    )

    def _l10n_cr_fe_sequence_code(
        self,
        tipo_comprobante,
        caja=None,
        numero_sucursal=None,
        numero_caja=None,
    ):
        self.ensure_one()
        if numero_sucursal is None or numero_caja is None:
            caja = caja or self.l10n_cr_fe_caja_id
            if not caja:
                self._l10n_cr_fe_asegurar_sucursal_caja_default()
                caja = self.l10n_cr_fe_caja_id
            if not caja:
                raise UserError(
                    _(
                        "Configure una sucursal y una caja FE en la pestaña Consecutivos "
                        "antes de emitir comprobantes."
                    )
                )
            numero_sucursal = caja.sucursal_id.numero
            numero_caja = caja.numero
        return (
            f"fe.{tipo_comprobante}.{self.id}"
            f".s{int(numero_sucursal):03d}.t{int(numero_caja):05d}"
        )

    def _l10n_cr_fe_get_or_create_sequence(self, tipo_comprobante, caja=None):
        self.ensure_one()
        caja = caja or self.l10n_cr_fe_caja_id
        if not caja:
            self._l10n_cr_fe_asegurar_sucursal_caja_default()
            caja = self.l10n_cr_fe_caja_id
        if not caja:
            raise UserError(
                _(
                    "Configure una sucursal y una caja FE en la pestaña Consecutivos "
                    "antes de emitir comprobantes."
                )
            )
        secuencia_modelo = self.env["ir.sequence"].sudo()
        codigo = self._l10n_cr_fe_sequence_code(tipo_comprobante, caja=caja)
        existente = secuencia_modelo.search(
            [("code", "=", codigo), ("company_id", "=", self.id)],
            limit=1,
        )
        if existente:
            return existente
        plantilla = secuencia_modelo.search(
            [("code", "=", f"fe.{tipo_comprobante}"), ("company_id", "=", False)],
            limit=1,
        )
        etiqueta = self.env["l10n_cr.codigo_catalogo_fe"].descripcion_por_clave_familia_y_codigo(
            "tipo_comprobante_fe",
            tipo_comprobante,
            f"Comprobante {tipo_comprobante}",
        )
        sucursal_txt = f"{int(caja.sucursal_id.numero):03d}"
        caja_txt = f"{int(caja.numero):05d}"
        nombre_base = plantilla.name if plantilla else f"FE — {etiqueta}"
        valores = {
            "name": f"{nombre_base} ({sucursal_txt}/{caja_txt})",
            "code": codigo,
            "prefix": plantilla.prefix if plantilla else "",
            "padding": plantilla.padding if plantilla else 10,
            "number_increment": plantilla.number_increment if plantilla else 1,
            "number_next": 1,
            "implementation": plantilla.implementation if plantilla else "no_gap",
            "company_id": self.id,
        }
        return secuencia_modelo.create(valores)

    def _l10n_cr_fe_asegurar_sucursal_caja_default(
        self,
        numero_sucursal=None,
        numero_caja=None,
        migrar_secuencias_legacy=True,
    ):
        """Crea sucursal/caja Hacienda por defecto si la compañía aún no las tiene."""
        Sucursal = self.env["l10n_cr.fe.sucursal"].sudo()
        Caja = self.env["l10n_cr.fe.caja"].sudo()
        for company in self:
            sucursal = company.l10n_cr_fe_sucursal_id
            if not sucursal:
                n_suc = int(
                    numero_sucursal
                    if numero_sucursal is not None
                    else (company.l10n_cr_fe_sucursal or 1)
                )
                if n_suc < 1:
                    n_suc = 1
                sucursal = Sucursal.search(
                    [("company_id", "=", company.id), ("numero", "=", n_suc)],
                    limit=1,
                )
                if not sucursal:
                    sucursal = Sucursal.with_context(active_test=False).search(
                        [("company_id", "=", company.id), ("numero", "=", n_suc)],
                        limit=1,
                    )
                    if sucursal:
                        sucursal.active = True
                if not sucursal:
                    sucursal = Sucursal.create(
                        {
                            "company_id": company.id,
                            "numero": n_suc,
                            "name": _("Principal"),
                        }
                    )
                company.with_context(ae360_skip_fe_secuencias=True).write(
                    {"l10n_cr_fe_sucursal_id": sucursal.id}
                )
            caja = company.l10n_cr_fe_caja_id
            if not caja or caja.sucursal_id != sucursal:
                n_caja = int(
                    numero_caja
                    if numero_caja is not None
                    else (company.l10n_cr_fe_terminal or 1)
                )
                if n_caja < 1:
                    n_caja = 1
                caja = Caja.search(
                    [("sucursal_id", "=", sucursal.id), ("numero", "=", n_caja)],
                    limit=1,
                )
                if not caja:
                    caja = Caja.with_context(active_test=False).search(
                        [("sucursal_id", "=", sucursal.id), ("numero", "=", n_caja)],
                        limit=1,
                    )
                    if caja:
                        caja.active = True
                if not caja:
                    caja = Caja.create(
                        {
                            "sucursal_id": sucursal.id,
                            "numero": n_caja,
                            "name": _("Caja 1"),
                        }
                    )
                company.with_context(ae360_skip_fe_secuencias=True).write(
                    {"l10n_cr_fe_caja_id": caja.id}
                )
            if migrar_secuencias_legacy:
                company._l10n_cr_fe_migrar_secuencias_legacy_a_caja(caja)
        return True

    def _l10n_cr_fe_migrar_secuencias_legacy_a_caja(self, caja):
        """Reasigna fe.XX.{company_id} a la caja por defecto conservando number_next."""
        self.ensure_one()
        if not caja:
            return
        Sequence = self.env["ir.sequence"].sudo()
        for tipo in self._L10N_CR_FE_TIPOS_SECUENCIA:
            codigo_nuevo = self._l10n_cr_fe_sequence_code(tipo, caja=caja)
            codigo_viejo = f"fe.{tipo}.{self.id}"
            nueva = Sequence.search(
                [("code", "=", codigo_nuevo), ("company_id", "=", self.id)],
                limit=1,
            )
            vieja = Sequence.search(
                [("code", "=", codigo_viejo), ("company_id", "=", self.id)],
                limit=1,
            )
            if vieja and nueva and vieja != nueva:
                next_vieja = int(
                    getattr(vieja, "number_next_actual", None) or vieja.number_next or 1
                )
                next_nueva = int(
                    getattr(nueva, "number_next_actual", None) or nueva.number_next or 1
                )
                if next_vieja > next_nueva:
                    nueva.number_next_actual = next_vieja
                vieja.write({"code": f"{codigo_viejo}.legacy", "active": False})
            elif vieja and not nueva:
                vieja.write({"code": codigo_nuevo})

    def _l10n_cr_fe_asegurar_secuencias_basicas(self):
        """Crea sucursal/caja default y secuencias FE 01–09 por cada caja."""
        self._l10n_cr_fe_asegurar_sucursal_caja_default()
        creadas = self.env["ir.sequence"]
        Caja = self.env["l10n_cr.fe.caja"].sudo()
        for company in self:
            cajas = Caja.search([("company_id", "=", company.id)])
            for caja in cajas:
                for tipo in self._L10N_CR_FE_TIPOS_SECUENCIA:
                    creadas |= company._l10n_cr_fe_get_or_create_sequence(tipo, caja=caja)
        return creadas

    def _l10n_cr_fe_next_sequence(self, tipo_comprobante, caja=None):
        self.ensure_one()
        secuencia = self._l10n_cr_fe_get_or_create_sequence(tipo_comprobante, caja=caja)
        return secuencia.next_by_id()

    def action_fe_test_conexion(self):
        self.ensure_one()
        comp = self.sudo()
        usuario = (comp.l10n_cr_fe_usuario_atv or "").strip()
        contrasena = (comp.l10n_cr_fe_contrasena_atv or "").strip()
        if not usuario or not contrasena:
            raise UserError(_("Configure el usuario y contraseña ATV antes de probar la conexión."))
        from odoo.addons.ae360_fe.cr_fe_services.hacienda.hacienda_client import probar_conexion_fe_compania

        timeout = int(comp.l10n_cr_fe_timeout or 20)
        return probar_conexion_fe_compania(
            ambiente=comp.l10n_cr_fe_ambiente or "staging",
            usuario=usuario,
            contrasena=contrasena,
            timeout=timeout,
            cookie_header=comp.l10n_cr_fe_waf_cookie or "",
        )

    def cron_fe_alerta_vencimiento_certificado(self):
        """Reservado: avisar por actividad/log si el p12 vence pronto."""
        hoy = datetime.now(timezone.utc).date()
        for empresa in self.search([("l10n_cr_fe_habilitado", "=", True)]):
            vencimiento = empresa.l10n_cr_fe_cert_vencimiento
            if vencimiento and (vencimiento - hoy).days <= 30:
                _logger.warning(
                    "ae360_fe: certificado p12 de %s vence el %s.",
                    empresa.name,
                    vencimiento,
                )
        return True
