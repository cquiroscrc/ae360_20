# -*- coding: utf-8 -*-
"""Registro de drivers de impresión AE360.

Cada driver es una función ``callable(impresora, contenido) -> int`` que devuelve
el número de bytes enviados. Permite añadir más simbologías o canales (USB,
CUPS/PDF) sin tocar las capas de negocio (``account.move``, ``product.template``).
"""

import json
import logging
import os
import subprocess

from odoo import _
from odoo.exceptions import UserError

from ..utils.impresora_red import enviar_bytes

_logger = logging.getLogger(__name__)


_DRIVERS = {}
_DRIVERS_METODO = {}


def registrar_driver(tipo, metodo_conexion=None):
    def _decorador(funcion):
        _DRIVERS[tipo] = funcion
        if metodo_conexion:
            _DRIVERS_METODO[metodo_conexion] = funcion
        return funcion
    return _decorador


def _obtener_driver_por_metodo(metodo):
    """Retorna el driver para un método de conexión específico."""
    return _DRIVERS_METODO.get(metodo)


def _obtener_driver_por_tipo(tipo):
    """Retorna el driver para un tipo de comando específico."""
    return _DRIVERS.get(tipo)


def imprimir(impresora, contenido):
    """Envía ``contenido`` a la ``impresora`` con soporte para fallback automático."""
    if not impresora:
        raise UserError(_("No se recibió ninguna impresora para enviar el trabajo."))

    metodos_a_probar = []

    if impresora.fallback_habilitado and impresora.fallback_secuencia:
        for metodo in impresora.fallback_secuencia:
            metodos_a_probar.append(metodo.code)
    else:
        metodos_a_probar = [impresora.metodo_conexion]

    errores = []
    for metodo in metodos_a_probar:
        driver = _obtener_driver_por_metodo(metodo)
        if not driver:
            errores.append(f"Método {metodo} no tiene driver implementado")
            continue

        try:
            bytes_enviados = driver(impresora, contenido)
            _logger.info(
                "AE360 print: %s bytes a %s (%s via %s)",
                bytes_enviados,
                impresora.display_name,
                impresora.tipo,
                metodo,
            )
            return bytes_enviados
        except Exception as e:
            error_msg = f"{metodo}: {str(e)}"
            errores.append(error_msg)
            _logger.warning("AE360 print fallback falló (%s): %s", metodo, str(e))
            continue

    raise UserError(
        _(
            "Error al imprimir. Métodos probados: %(metodos)s.\nErrores: %(errores)s"
        )
        % {
            "metodos": ", ".join(metodos_a_probar),
            "errores": " | ".join(errores),
        }
    )


@registrar_driver("escpos_red", "tcp_raw")
def _driver_escpos_tcp(impresora, contenido):
    if not isinstance(contenido, (bytes, bytearray)):
        raise UserError(_("El driver ESC/POS espera bytes (use ConstructorEscpos)."))
    return enviar_bytes(impresora.ip, impresora.puerto, contenido, timeout=impresora.timeout)


@registrar_driver("zpl_red", "tcp_raw")
def _driver_zpl_tcp(impresora, contenido):
    if isinstance(contenido, (bytes, bytearray)):
        datos = bytes(contenido)
    elif isinstance(contenido, str):
        datos = contenido.encode("ascii", errors="replace")
    else:
        raise UserError(_("El driver ZPL espera texto ZPL o bytes."))
    return enviar_bytes(impresora.ip, impresora.puerto, datos, timeout=impresora.timeout)


@registrar_driver("pdf_qweb", "cups")
def _driver_pdf_qweb(impresora, contenido):
    raise UserError(
        _(
            "El driver PDF/CUPS aún no está implementado. "
            "Añada o configure una impresora de tipo «ESC/POS por red» o «ZPL por red»."
        )
    )


@registrar_driver("escpos_red", "smb")
def _driver_smb(impresora, contenido):
    """Imprime via SMB/CIFS a Windows printer share."""
    if not impresora.smb_servidor or not impresora.smb_compartir:
        raise UserError(_("Faltan datos de configuración SMB (servidor o share)."))

    if isinstance(contenido, str):
        datos = contenido.encode("utf-8")
    elif isinstance(contenido, (bytes, bytearray)):
        datos = contenido
    else:
        raise UserError(_("Contenido inválido para SMB."))

    share_path = f"//{impresora.smb_servidor}/{impresora.smb_compartir}"

    try:
        import tempfile
        with tempfile.NamedTemporaryFile(mode='wb', suffix='.tmp', delete=False) as f:
            f.write(datos)
            temp_file = f.name

        cmd = ["smbclient", share_path]
        if impresora.smb_usuario:
            cmd.extend(["-U", impresora.smb_usuario])
            if impresora.smb_password:
                cmd.extend([f"%{impresora.smb_password}"])
        else:
            cmd.append("-N")

        cmd.extend(["-c", f"print {temp_file}"])

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)

        if temp_file and os.path.exists(temp_file):
            try:
                os.unlink(temp_file)
            except Exception:
                pass

        if result.returncode != 0:
            raise UserError(
                _("Error SMB: %(error)s")
                % {"error": result.stderr or result.stdout or "Comando falló"}
            )

        return len(datos)

    except FileNotFoundError:
        raise UserError(
            _("SMB no disponible. Instale \"smbclient\" (paquete smbclient) en el servidor.")
        )
    except subprocess.TimeoutExpired:
        raise UserError(_("Tiempo de espera agotado para SMB."))
    except Exception as e:
        raise UserError(_("Error al imprimir por SMB: %(error)s") % {"error": str(e)})


@registrar_driver("escpos_red", "cups")
def _driver_cups(impresora, contenido):
    """Imprime via CUPS."""
    if not impresora.cups_cola:
        raise UserError(_("Falta el nombre de la cola CUPS."))

    if isinstance(contenido, str):
        datos = contenido.encode("utf-8")
    elif isinstance(contenido, (bytes, bytearray)):
        datos = contenido
    else:
        raise UserError(_("Contenido inválido para CUPS."))

    try:
        import cups
        conn = cups.Connection()
        conn.printFile(impresora.cups_cola, "print_job.txt", "AE360 Print", {})
        return len(datos)
    except ImportError:
        raise UserError(
            _("CUPS no disponible. Instale la librería \"pycups\" en el servidor.")
        )
    except Exception as e:
        raise UserError(_("Error al imprimir por CUPS: %(error)s") % {"error": str(e)})


@registrar_driver("escpos_red", "lpd")
def _driver_lpd(impresora, contenido):
    """Imprime via LPD (Line Printer Daemon)."""
    if not impresora.lpd_servidor:
        raise UserError(_("Falta la dirección del servidor LPD."))

    cola = impresora.lpd_cola or "lp"
    puerto = 515

    if isinstance(contenido, str):
        datos = contenido.encode("utf-8")
    elif isinstance(contenido, (bytes, bytearray)):
        datos = contenido
    else:
        raise UserError(_("Contenido inválido para LPD."))

    import socket

    try:
        with socket.create_connection((impresora.lpd_servidor, puerto), timeout=impresora.timeout or 15) as sock:
            control = f"{cola}\n".encode("ascii")
            sock.sendall(control)
            sock.sendall(datos)
            sock.sendall(b"\n")
        return len(datos)
    except Exception as e:
        raise UserError(_("Error al imprimir por LPD: %(error)s") % {"error": str(e)})


@registrar_driver("escpos_red", "http")
def _driver_http(impresora, contenido):
    """Imprime via HTTP/Web Service."""
    if not impresora.http_url:
        raise UserError(_("Falta la URL del servicio HTTP."))

    if isinstance(contenido, str):
        datos = contenido.encode("utf-8")
    elif isinstance(contenido, (bytes, bytearray)):
        datos = contenido
    else:
        raise UserError(_("Contenido inválido para HTTP."))

    headers = {}
    content_type = impresora.http_content_type or "application/octet-stream"
    headers["Content-Type"] = content_type

    if impresora.http_headers:
        try:
            extra_headers = json.loads(impresora.http_headers)
            headers.update(extra_headers)
        except json.JSONDecodeError:
            _logger.warning("Headers HTTP inválidos, ignorados: %s", impresora.http_headers)

    if impresora.http_usuario and impresora.http_password:
        import base64
        auth = base64.b64encode(f"{impresora.http_usuario}:{impresora.http_password}".encode()).decode()
        headers["Authorization"] = f"Basic {auth}"

    try:
        import requests
        method = impresora.http_metodo or "POST"
        response = requests.request(
            method=method,
            url=impresora.http_url,
            data=datos,
            headers=headers,
            timeout=impresora.timeout or 15,
        )
        if response.status_code >= 400:
            raise UserError(
                _("HTTP error %(code)s: %(msg)s")
                % {"code": response.status_code, "msg": response.text[:200]}
            )
        return len(datos)
    except ImportError:
        raise UserError(
            _("requests no disponible. Instale la librería \"requests\" en el servidor.")
        )
    except Exception as e:
        raise UserError(_("Error al imprimir por HTTP: %(error)s") % {"error": str(e)})


@registrar_driver("escpos_red", "serial")
def _driver_serial(impresora, contenido):
    """Imprime via puerto serie RS-232."""
    if not impresora.serial_puerto:
        raise UserError(_("Falta el puerto serie."))

    if isinstance(contenido, str):
        datos = contenido.encode("utf-8")
    elif isinstance(contenido, (bytes, bytearray)):
        datos = contenido
    else:
        raise UserError(_("Contenido inválido para serie."))

    try:
        import serial
        baudrate = impresora.serial_baudrate or 19200
        bytesize = int(impresora.serial_bytesize or 8)
        parity = impresora.serial_parity or "N"
        stopbits = float(impresora.serial_stopbits or 1)
        timeout = impresora.serial_timeout or 5.0

        with serial.Serial(
            port=impresora.serial_puerto,
            baudrate=baudrate,
            bytesize=bytesize,
            parity=parity,
            stopbits=stopbits,
            timeout=timeout,
        ) as ser:
            ser.write(datos)
            ser.flush()

        return len(datos)
    except ImportError:
        raise UserError(
            _("pyserial no disponible. Instale la librería \"pyserial\" en el servidor.")
        )
    except serial.SerialException as e:
        raise UserError(_("Error de puerto serie: %(error)s") % {"error": str(e)})
    except Exception as e:
        raise UserError(_("Error al imprimir por serie: %(error)s") % {"error": str(e)})


@registrar_driver("escpos_red", "usb")
def _driver_usb(impresora, contenido):
    """Imprime via USB directo."""
    if not impresora.usb_vendor or not impresora.usb_product:
        raise UserError(_("Faltan Vendor ID y/o Product ID para USB."))

    if isinstance(contenido, str):
        datos = contenido.encode("utf-8")
    elif isinstance(contenido, (bytes, bytearray)):
        datos = contenido
    else:
        raise UserError(_("Contenido inválido para USB."))

    try:
        import usb.core
        import usb.util

        vendor_id = int(impresora.usb_vendor, 16)
        product_id = int(impresora.usb_product, 16)
        interface = impresora.usb_interface or 0
        timeout = int((impresora.usb_timeout or 5.0) * 1000)

        dev = usb.core.find(idVendor=vendor_id, idProduct=product_id)
        if dev is None:
            raise UserError(
                _("No se encontró dispositivo USB %(vendor)s:%(product)s")
                % {"vendor": impresora.usb_vendor, "product": impresora.usb_product}
            )

        if dev.is_kernel_driver_active(interface):
            dev.detach_kernel_driver(interface)

        dev.set_configuration()

        cfg = dev.get_active_configuration()
        intf = cfg[(interface, 0)]
        ep_out = usb.util.find_descriptor(
            intf, custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress) == usb.util.ENDPOINT_OUT
        )

        if ep_out is None:
            raise UserError(_("No se encontró endpoint de salida USB."))

        ep_out.write(datos, timeout=timeout)

        usb.util.dispose_resources(dev)

        return len(datos)

    except ImportError:
        raise UserError(
            _("pyusb no disponible. Instale la librería \"pyusb\" en el servidor.")
        )
    except Exception as e:
        raise UserError(_("Error al imprimir por USB: %(error)s") % {"error": str(e)})


def _driver_zpl_smb(impresora, contenido):
    """ZPL via SMB."""
    return _driver_smb(impresora, contenido)


def _driver_zpl_cups(impresora, contenido):
    """ZPL via CUPS."""
    return _driver_cups(impresora, contenido)


def _driver_zpl_lpd(impresora, contenido):
    """ZPL via LPD."""
    return _driver_lpd(impresora, contenido)


def _driver_zpl_http(impresora, contenido):
    """ZPL via HTTP."""
    return _driver_http(impresora, contenido)


def _driver_zpl_serial(impresora, contenido):
    """ZPL via Serial."""
    return _driver_serial(impresora, contenido)


def _driver_zpl_usb(impresora, contenido):
    """ZPL via USB."""
    return _driver_usb(impresora, contenido)



def _pdf_por_cups(impresora, datos_pdf):
    """Envía un PDF ya generado a una cola CUPS (sin vista previa en navegador)."""
    if not impresora.cups_cola:
        raise UserError(_("Falta el nombre de la cola CUPS."))
    import tempfile

    try:
        import cups
    except ImportError:
        raise UserError(
            _("CUPS no disponible. Instale la librería \"pycups\" en el servidor.")
        )
    ruta_tmp = None
    try:
        fd, ruta_tmp = tempfile.mkstemp(suffix=".pdf", prefix="ae360_pdf_")
        os.write(fd, datos_pdf)
        os.close(fd)
        conexion = cups.Connection()
        opciones = {"document-format": "application/pdf"}
        try:
            conexion.printFile(impresora.cups_cola, ruta_tmp, "AE360", opciones)
        except Exception:
            conexion.printFile(impresora.cups_cola, ruta_tmp, "AE360", {})
    finally:
        if ruta_tmp and os.path.isfile(ruta_tmp):
            try:
                os.unlink(ruta_tmp)
            except OSError:
                pass
    return len(datos_pdf)


def _pdf_por_smb(impresora, datos_pdf):
    if not impresora.smb_servidor or not impresora.smb_compartir:
        raise UserError(_("Faltan datos de configuración SMB (servidor o share)."))
    import tempfile

    ruta_compartido = f"//{impresora.smb_servidor}/{impresora.smb_compartir}"
    ruta_tmp = None
    try:
        fd, ruta_tmp = tempfile.mkstemp(suffix=".pdf", prefix="ae360_pdf_")
        os.write(fd, datos_pdf)
        os.close(fd)
        cmd = ["smbclient", ruta_compartido]
        if impresora.smb_usuario:
            cmd.extend(["-U", impresora.smb_usuario])
            if impresora.smb_password:
                cmd.extend([f"%{impresora.smb_password}"])
        else:
            cmd.append("-N")
        cmd.extend(["-c", f"print {ruta_tmp}"])
        resultado = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if resultado.returncode != 0:
            raise UserError(
                _("Error SMB: %(error)s")
                % {"error": resultado.stderr or resultado.stdout or "Comando falló"}
            )
        return len(datos_pdf)
    except FileNotFoundError:
        raise UserError(
            _("SMB no disponible. Instale \"smbclient\" (paquete smbclient) en el servidor.")
        )
    except subprocess.TimeoutExpired:
        raise UserError(_("Tiempo de espera agotado para SMB."))
    finally:
        if ruta_tmp and os.path.isfile(ruta_tmp):
            try:
                os.unlink(ruta_tmp)
            except OSError:
                pass


def _pdf_por_http(impresora, datos_pdf):
    if not impresora.http_url:
        raise UserError(_("Falta la URL del servicio HTTP."))
    headers = {"Content-Type": "application/pdf"}
    if impresora.http_headers:
        try:
            headers.update(json.loads(impresora.http_headers))
        except json.JSONDecodeError:
            _logger.warning("Headers HTTP inválidos, ignorados: %s", impresora.http_headers)
    if impresora.http_usuario and impresora.http_password:
        import base64

        auth = base64.b64encode(
            f"{impresora.http_usuario}:{impresora.http_password}".encode()
        ).decode()
        headers["Authorization"] = f"Basic {auth}"
    try:
        import requests

        metodo = impresora.http_metodo or "POST"
        respuesta = requests.request(
            method=metodo,
            url=impresora.http_url,
            data=datos_pdf,
            headers=headers,
            timeout=impresora.timeout or 60,
        )
        if respuesta.status_code >= 400:
            raise UserError(
                _("HTTP error %(code)s: %(msg)s")
                % {"code": respuesta.status_code, "msg": respuesta.text[:200]}
            )
        return len(datos_pdf)
    except ImportError:
        raise UserError(
            _("requests no disponible. Instale la librería \"requests\" en el servidor.")
        )


def _imprimir_documento_pdf_por_metodo(impresora, datos_pdf, metodo):
    if metodo == "cups":
        return _pdf_por_cups(impresora, datos_pdf)
    if metodo == "smb":
        return _pdf_por_smb(impresora, datos_pdf)
    if metodo == "http":
        return _pdf_por_http(impresora, datos_pdf)
    raise UserError(
        _(
            "El método «%(metodo)s» no admite envío directo de PDF desde el servidor. "
            "Use CUPS, SMB, HTTP o una cola del agente Windows."
        )
        % {"metodo": metodo}
    )


def imprimir_documento_pdf(impresora, bytes_pdf):
    """Entrega a la cola un PDF generado por el motor de informes (sin abrir vista previa)."""
    if not impresora:
        raise UserError(_("No se recibió ninguna impresora para enviar el trabajo."))
    if isinstance(bytes_pdf, (bytes, bytearray)):
        datos_pdf = bytes(bytes_pdf)
    elif isinstance(bytes_pdf, str):
        datos_pdf = bytes_pdf.encode("latin1")
    else:
        raise UserError(_("Contenido PDF inválido."))

    metodos_a_probar = []
    if impresora.fallback_habilitado and impresora.fallback_secuencia:
        for metodo in impresora.fallback_secuencia:
            metodos_a_probar.append(metodo.code)
    else:
        metodos_a_probar = [impresora.metodo_conexion]

    errores = []
    for metodo in metodos_a_probar:
        try:
            enviados = _imprimir_documento_pdf_por_metodo(impresora, datos_pdf, metodo)
            _logger.info(
                "AE360 print PDF: %s bytes a %s (vía %s)",
                enviados,
                impresora.display_name,
                metodo,
            )
            return enviados
        except Exception as error:  # noqa: BLE001
            errores.append(f"{metodo}: {str(error)}")
            _logger.warning("AE360 print PDF fallback falló (%s): %s", metodo, str(error))
            continue

    raise UserError(
        _(
            "Error al imprimir el PDF. Métodos probados: %(metodos)s.\nErrores: %(errores)s"
        )
        % {
            "metodos": ", ".join(metodos_a_probar),
            "errores": " | ".join(errores),
        }
    )


_DRIVERS_METODO["smb_zpl"] = _driver_zpl_smb
_DRIVERS_METODO["cups_zpl"] = _driver_zpl_cups
_DRIVERS_METODO["lpd_zpl"] = _driver_zpl_lpd
_DRIVERS_METODO["http_zpl"] = _driver_zpl_http
_DRIVERS_METODO["serial_zpl"] = _driver_zpl_serial
_DRIVERS_METODO["usb_zpl"] = _driver_zpl_usb