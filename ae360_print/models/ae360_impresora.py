# -*- coding: utf-8 -*-

import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)


PROPOSITOS = [
    ("facturas", "Facturas / tickets"),
    ("etiquetas", "Etiquetas / colillas"),
]

TIPOS = [
    ("escpos_red", "ESC/POS por red (Epson y compatibles)"),
    ("zpl_red", "ZPL por red (Zebra)"),
    (
        "pdf_qweb",
        "Impresora de oficina / documento (PDF, sin bytes térmicos)",
    ),
]

METODOS_CONEXION = [
    ("tcp_raw", "TCP RAW (9100)"),
    ("smb", "SMB/CIFS (Windows)"),
    ("cups", "CUPS (Linux)"),
    ("lpd", "LPD (Line Printer Daemon)"),
    ("http", "HTTP/Web Service"),
    ("serial", "Serial/RS-232"),
    ("usb", "USB directo"),
]

METODOS_FALLBACK = [
    ("tcp_raw", "TCP RAW"),
    ("smb", "SMB/CIFS"),
    ("cups", "CUPS"),
    ("lpd", "LPD"),
    ("http", "HTTP"),
    ("serial", "Serial"),
    ("usb", "USB"),
]


class AE360Impresora(models.Model):
    _name = "ae360.impresora"
    _description = "Impresora AE360"
    _rec_name = "name"
    _order = "company_id, proposito, orden_seleccion, name"

    name = fields.Char(string="Nombre", required=True, default="Nueva impresora")
    orden_seleccion = fields.Integer(
        string="Prioridad",
        default=10,
        help="Menor número = se elige antes cuando hay varias impresoras del mismo propósito "
        "(misma compañía y mismo ámbito: su usuario o compartida).",
    )
    company_id = fields.Many2one(
        "res.company",
        string="Compañía",
        required=True,
        default=lambda self: self.env.company,
    )
    user_id = fields.Many2one(
        "res.users",
        string="Usuario / Estación",
        help="Si se asigna, esta impresora solo se usará desde la estación de este usuario. "
        "Dejar vacío para impresora compartida (cualquier usuario la puede usar).",
    )
    proposito = fields.Selection(
        selection=PROPOSITOS,
        string="Propósito",
        required=True,
    )
    tipo = fields.Selection(
        selection=TIPOS,
        string="Tipo",
        required=True,
    )
    ip = fields.Char(string="Dirección IP")
    puerto = fields.Integer(string="Puerto", default=9100)
    timeout = fields.Integer(
        string="Tiempo de espera (seg)",
        default=15,
        help="Tiempo máximo para conectar y enviar bytes a la impresora.",
    )
    por_defecto = fields.Boolean(
        string="Por defecto",
        default=False,
        help="Marcada cuando esta es la impresora a usar para su propósito y compañía. "
        "Solo puede haber una marcada por (compañía, propósito).",
    )
    activa = fields.Boolean(string="Activa", default=True)
    ae360_auto_sync = fields.Boolean(string="Auto-sincronizada", default=False, readonly=True, copy=False)

    estado_conexion = fields.Selection(
        [
            ("desconocido", "Sin probar"),
            ("en_linea", "En línea"),
            ("sin_conexion", "Sin conexión"),
            ("error", "Error"),
        ],
        string="Estado de conexión",
        default="desconocido",
        readonly=True,
    )
    ultima_prueba = fields.Datetime(
        string="Última prueba",
        readonly=True,
    )
    resultado_prueba = fields.Text(
        string="Resultado de la última prueba",
        readonly=True,
    )

    metodo_conexion = fields.Selection(
        selection=METODOS_CONEXION,
        string="Método de conexión",
        required=True,
        default="tcp_raw",
    )

    impresora_agente_id = fields.Many2one(
        "ae360.print.client.printer",
        string="Cola en agente Windows",
        ondelete="set null",
        help="Si se elige, el trabajo se envía al programa cliente en la estación (no sale por TCP desde Odoo). "
        "Deje vacío para impresión directa desde el servidor a IP/puerto.",
    )

    # Campos para configuración SMB
    smb_servidor = fields.Char(string="Servidor SMB")
    smb_compartir = fields.Char(string="Recurso compartido")
    smb_usuario = fields.Char(string="Usuario SMB")
    smb_password = fields.Char(string="Contraseña SMB")

    # Campos para configuración CUPS
    cups_cola = fields.Char(string="Cola CUPS")

    # Campos para configuración LPD
    lpd_servidor = fields.Char(string="Servidor LPD")
    lpd_cola = fields.Char(string="Cola LPD")

    # Campos para configuración HTTP
    http_url = fields.Char(string="URL")
    http_metodo = fields.Selection(
        [("GET", "GET"), ("POST", "POST"), ("PUT", "PUT")],
        string="Método HTTP",
        default="POST",
    )
    http_content_type = fields.Char(string="Content-Type", default="application/octet-stream")
    http_usuario = fields.Char(string="Usuario HTTP")
    http_password = fields.Char(string="Contraseña HTTP")
    http_headers = fields.Text(string="Headers adicionales")

    # Campos para configuración Serial
    serial_puerto = fields.Char(string="Puerto serial", default="/dev/ttyS0")
    serial_baudrate = fields.Integer(string="Baudrate", default=9600)
    serial_bytesize = fields.Integer(string="Bytesize", default=8)
    serial_parity = fields.Selection(
        [("N", "None"), ("E", "Even"), ("O", "Odd")],
        string="Paridad",
        default="N",
    )
    serial_stopbits = fields.Integer(string="Stop bits", default=1)
    serial_timeout = fields.Integer(string="Timeout serial", default=15)

    # Campos para configuración USB
    usb_vendor = fields.Char(string="Vendor ID", default="0x04b8")
    usb_product = fields.Char(string="Product ID", default="0x0e15")
    usb_interface = fields.Integer(string="Interfaz USB", default=0)
    usb_timeout = fields.Integer(string="Timeout USB", default=15)

    # Fallback
    fallback_habilitado = fields.Boolean(
        string="Fallback habilitado",
        default=True,
    )
    fallback_secuencia = fields.Many2many(
        "ae360.impresora.metodo_fallback",
        string="Secuencia de métodos (misma impresora)",
        help="Si falla el método de conexión principal, se prueban en este orden (TCP, SMB, CUPS…). "
        "Para elegir entre varias impresoras físicas distintas, use el campo «Prioridad» de cada ficha.",
    )

    historial_pruebas = fields.One2many(
        "ae360.impresora.log_prueba",
        "impresora_id",
        string="Historial de pruebas",
    )

    @api.constrains("impresora_agente_id", "ip", "puerto", "metodo_conexion")
    def _check_ip_o_agente(self):
        for rec in self:
            if rec.impresora_agente_id:
                continue
            if rec.metodo_conexion == "tcp_raw" and (not rec.ip or not rec.puerto):
                raise ValidationError(
                    _("Indique IP y puerto, o seleccione una cola en el agente Windows.")
                )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("name"):
                vals["name"] = self._generate_name(vals)
        return super().create(vals_list)

    def _generate_name(self, vals):
        """Genera un nombre por defecto basado en los datos proporcionados."""
        proposito = vals.get("proposito", "")
        tipo = vals.get("tipo", "")
        ip = vals.get("ip", "")
        partes = []
        proposito_map = dict(PROPOSITOS)
        if proposito:
            partes.append(proposito_map.get(proposito, proposito).split("/")[0].strip())
        tipo_map = dict(TIPOS)
        if tipo:
            tipo_name = tipo_map.get(tipo, tipo).split("(")[0].strip()
            partes.append(tipo_name)
        if ip:
            partes.append(ip)
        if not partes:
            return "Nueva impresora"
        return " - ".join(partes)

    def write(self, vals):
        if "por_defecto" in vals and vals["por_defecto"]:
            self._desactivar_otros_por_defecto(
                vals.get("company_id", False),
                vals.get("proposito", False),
            )
        return super().write(vals)

    def _desactivar_otros_por_defecto(self, company_id, proposito):
        """Desactiva el flag por_defecto de otras impresoras con misma compañía y propósito."""
        domain = [
            ("por_defecto", "=", True),
            ("id", "not in", self.ids),
        ]
        if company_id:
            domain.append(("company_id", "=", company_id))
        elif self:
            domain.append(("company_id", "=", self[0].company_id.id))
        if proposito:
            domain.append(("proposito", "=", proposito))
        elif self:
            domain.append(("proposito", "=", self[0].proposito))
        others = self.search(domain)
        if others:
            others.write({"por_defecto": False})

    def name_get(self):
        """Muestra el nombre con información adicional en el breadcrumb."""
        result = []
        for rec in self:
            name = rec.name
            if rec.impresora_agente_id:
                name = f"{rec.name} → {rec.impresora_agente_id.name}"
            elif rec.ip:
                name = f"{rec.name} ({rec.ip}:{rec.puerto})"
            result.append((rec.id, name))
        return result

    @api.onchange("proposito", "tipo", "ip")
    def _onchange_nombre_auto(self):
        """Actualiza el nombre automáticamente si está vacío o es genérico."""
        if self.name and self.name not in ("Nueva impresora", ""):
            return
        self.name = self._generate_name({
            "proposito": self.proposito,
            "tipo": self.tipo,
            "ip": self.ip,
        })

    def action_probar_conexion(self):
        """Prueba la conexión con la impresora."""
        self.ensure_one()
        if self.impresora_agente_id:
            estacion = self.impresora_agente_id.client_id
            en_linea = estacion.is_online
            mensaje = _(
                "Destino por agente Windows: estación «%(est)s», cola «%(cola)s». "
                "Estado último ping: %(estado)s"
            ) % {
                "est": estacion.name,
                "cola": self.impresora_agente_id.name,
                "estado": _("conectada") if en_linea else _("sin señal reciente"),
            }
            self._registrar_prueba(en_linea, mensaje)
            self.estado_conexion = "en_linea" if en_linea else "sin_conexion"
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Impresora por agente"),
                    "message": mensaje,
                    "type": "success" if en_linea else "warning",
                    "sticky": False,
                },
            }
        from .drivers import get_driver

        driver = get_driver(self)
        if not driver:
            self._registrar_prueba(False, _("No se encontró driver para %s", self.metodo_conexion))
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Error"),
                    "message": _("No se encontró driver para el método %s", self.metodo_conexion),
                    "type": "danger",
                    "sticky": False,
                },
            }

        try:
            exito, mensaje = driver.probar_conexion()
            self._registrar_prueba(exito, mensaje)
            self.estado_conexion = "en_linea" if exito else "sin_conexion"
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Resultado de la prueba"),
                    "message": mensaje,
                    "type": "success" if exito else "danger",
                    "sticky": False,
                },
            }
        except Exception as e:
            self.estado_conexion = "error"
            mensaje = str(e)
            self._registrar_prueba(False, mensaje)
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Error"),
                    "message": mensaje,
                    "type": "danger",
                    "sticky": False,
                },
            }

    def _registrar_prueba(self, exito, mensaje):
        """Registra una prueba en el historial."""
        self.ensure_one()
        self.env["ae360.impresora.log_prueba"].create({
            "impresora_id": self.id,
            "exitoso": exito,
            "mensaje": mensaje,
        })
        self.ultima_prueba = fields.Datetime.now()
        self.resultado_prueba = mensaje

    def usa_salida_en_bytes_brutos(self):
        """Ticket térmico ESC/POS o etiqueta ZPL por flujo binario RAW."""
        self.ensure_one()
        return self.tipo in ("escpos_red", "zpl_red")

    def _enviar_datos(self, datos):
        """Envía datos a la impresora usando el método de conexión configurado."""
        self.ensure_one()
        from .drivers import get_driver

        driver = get_driver(self)
        if not driver:
            raise UserError(_("No se encontró driver para %s", self.metodo_conexion))
        return driver.enviar(datos)

    @api.model
    def action_detectar_impresoras_red(self, ip_inicio, ip_fin, puertos, timeout, empresa_id=None):
        """Detecta impresoras en un rango de IPs."""
        import ipaddress
        import socket

        inicio = ipaddress.IPv4Address(ip_inicio)
        fin = ipaddress.IPv4Address(ip_fin)
        if empresa_id is None:
            empresa_id = self.env.company.id

        impresoras_creadas = self.env["ae360.impresora"]
        total = int(fin) - int(inicio) + 1

        for i in range(int(inicio), int(fin) + 1):
            ip_actual = str(ipaddress.IPv4Address(i))
            for puerto in puertos:
                try:
                    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    sock.settimeout(timeout)
                    resultado = sock.connect_ex((ip_actual, puerto))
                    sock.close()
                    if resultado == 0:
                        nombre = f"Impresora {ip_actual}:{puerto}"
                        existente = self.search([
                            ("ip", "=", ip_actual),
                            ("puerto", "=", puerto),
                            ("company_id", "=", empresa_id),
                        ], limit=1)
                        if not existente:
                            nuevo_metodo = "tcp_raw" if puerto == 9100 else "lpd" if puerto == 515 else "cups"
                            nueva = self.create({
                                "name": nombre,
                                "company_id": empresa_id,
                                "proposito": "facturas",
                                "tipo": "escpos_red" if puerto == 9100 else "zpl_red",
                                "metodo_conexion": nuevo_metodo,
                                "ip": ip_actual,
                                "puerto": puerto,
                                "timeout": int(timeout),
                            })
                            impresoras_creadas |= nueva
                            _logger.info(f"Impresora detectada: {nombre}")
                except Exception as e:
                    _logger.debug(f"Error escaneando {ip_actual}:{puerto}: {e}")

        return impresoras_creadas

    def imprimir_texto(self, texto):
        """Envía texto plano a la impresora."""
        self.ensure_one()
        return self._enviar_datos(texto.encode("utf-8"))

    def imprimir_zpl(self, zpl):
        """Envía comandos ZPL a la impresora."""
        self.ensure_one()
        if isinstance(zpl, str):
            zpl = zpl.encode("utf-8")
        return self._enviar_datos(zpl)

    def imprimir_escpos(self, datos):
        """Envía comandos ESC/POS a la impresora."""
        self.ensure_one()
        if isinstance(datos, str):
            datos = datos.encode("utf-8")
        return self._enviar_datos(datos)

    def _buscar(self, proposito, company_id=None, user_id=None):
        """Busca una impresora según propósito, compañía y usuario."""
        if company_id is None:
            company_id = self.env.company.id
        if user_id is None:
            user_id = self.env.user.id

        domain = [
            ("proposito", "=", proposito),
            ("company_id", "=", company_id),
            ("activa", "=", True),
        ]

        usuario_impresoras = self.search(
            domain + [("user_id", "=", user_id)],
            order="por_defecto DESC, orden_seleccion ASC, id ASC",
            limit=1,
        )
        if usuario_impresoras:
            return usuario_impresoras

        compartidas = self.search(
            domain + [("user_id", "=", False)],
            order="por_defecto DESC, orden_seleccion ASC, id ASC",
            limit=1,
        )
        if compartidas:
            return compartidas

        return self.env["ae360.impresora"]
