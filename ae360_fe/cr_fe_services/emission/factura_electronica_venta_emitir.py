# -*- coding: utf-8 -*-
"""Emisión automática FE v4.4: factura (01), ND (02), NC (03), tiquete (04) + Hacienda."""

from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

from odoo import _, fields
from odoo.exceptions import UserError

from odoo.addons.ae360_fe.models.l10n_cr_ubicacion import (
    codigo_xml_canton_cr,
    codigo_xml_distrito_cr,
    codigo_xml_provincia_cr,
)

from ..hacienda.hacienda_client import HaciendaClient, mapear_ind_estado_hacienda_a_fe
from ..utils.decimal_hacienda_cr import formato_monto_xml_cr
from ..validation._base_validacion_hacienda_cr import ErrorValidacionReglasHacienda
from ..xml_core.key_generator import KeyGenerator, numero_identificacion_para_comprobante
from ..xml_core.xml_signer import XMLSigner
from ..xsd.xsd_validator import (
    validar_esquema_xsd_comprobante_v44,
    validar_reglas_hacienda_comprobante_v44,
)
from .comprobante_xml_cierre_v44 import agregar_nodo_otros_comprobante
from .linea_detalle_comprobante_v44 import (
    ClaveDesgloseImpuesto,
    agregar_impuestos_y_cierre_linea_detalle,
    agregar_total_desglose_impuesto_resumen,
)

_logger = logging.getLogger(__name__)

_ZONA_CR = ZoneInfo("America/Costa_Rica")
_BASE_NS = "https://cdn.comprobanteselectronicos.go.cr/xml-schemas/v4.4"
PROVEEDOR_SISTEMAS = "3101000000"

_SERVICIOS_UNIDAD = frozenset({"Sp", "Spe", "St", "Os", "h", "Al", "Alc", "I", "Cm"})

_ESTADOS_BLOQUEAN_EMISION = frozenset(
    {"aceptado", "aceptado_par", "enviado", "procesando", "rechazado"}
)

_TIPOS_EMISION_AUTOMATICA = frozenset({"01", "02", "03", "04"})

_CONFIG_TIPO_COMPROBANTE: dict[str, dict[str, Any]] = {
    "01": {
        "etiqueta_raiz": "FacturaElectronica",
        "namespace": f"{_BASE_NS}/facturaElectronica",
        "tipo_validacion_fe": "FE",
        "codigo_actividad_emisor": True,
        "codigo_actividad_receptor_opcional": True,
        "informacion_referencia_obligatoria": False,
    },
    "02": {
        "etiqueta_raiz": "NotaDebitoElectronica",
        "namespace": f"{_BASE_NS}/notaDebitoElectronica",
        "tipo_validacion_fe": "ND",
        "codigo_actividad_emisor": False,
        "codigo_actividad_receptor_opcional": True,
        "informacion_referencia_obligatoria": True,
    },
    "03": {
        "etiqueta_raiz": "NotaCreditoElectronica",
        "namespace": f"{_BASE_NS}/notaCreditoElectronica",
        "tipo_validacion_fe": "NC",
        "codigo_actividad_emisor": False,
        "codigo_actividad_receptor_opcional": True,
        "informacion_referencia_obligatoria": True,
    },
    "04": {
        "etiqueta_raiz": "TiqueteElectronico",
        "namespace": f"{_BASE_NS}/tiqueteElectronico",
        "tipo_validacion_fe": "TE",
        "codigo_actividad_emisor": True,
        "codigo_actividad_receptor_opcional": False,
        "informacion_referencia_obligatoria": False,
    },
}


def _solo_digitos(valor: str) -> str:
    return "".join(c for c in (valor or "") if c.isdigit())


def _subelemento_texto(padre: ET.Element, nombre: str, texto: str | int | float | Decimal) -> None:
    elemento = ET.SubElement(padre, nombre)
    elemento.text = str(texto).strip()


def _fecha_emision_iso(movimiento) -> str:
    momento = fields.Datetime.context_timestamp(movimiento, fields.Datetime.now())
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=_ZONA_CR)
    else:
        momento = momento.astimezone(_ZONA_CR)
    return momento.isoformat(timespec="seconds")


def _fecha_referencia_iso(fecha) -> str:
    if not fecha:
        return datetime.now(_ZONA_CR).isoformat(timespec="seconds")
    if isinstance(fecha, datetime):
        if fecha.tzinfo is None:
            fecha = fecha.replace(tzinfo=_ZONA_CR)
        return fecha.astimezone(_ZONA_CR).isoformat(timespec="seconds")
    if isinstance(fecha, date):
        return datetime.combine(fecha, datetime.min.time(), tzinfo=_ZONA_CR).isoformat(
            timespec="seconds"
        )
    return str(fecha)


def _tipo_cambio_xml(movimiento) -> Decimal:
    compania = movimiento.company_id
    moneda = movimiento.currency_id or compania.currency_id
    if not moneda or moneda.name == "CRC":
        return Decimal("1")
    try:
        tasa = moneda._convert(
            Decimal("1"),
            compania.currency_id,
            compania,
            movimiento.invoice_date or fields.Date.context_today(movimiento),
        )
        return Decimal(str(tasa))
    except Exception:  # noqa: BLE001
        return Decimal("1")


def _codigos_ubicacion_emisor(compania) -> dict[str, str]:
    provincia_m2o = compania.l10n_cr_ubicacion_provincia_id
    canton_m2o = compania.l10n_cr_ubicacion_canton_id
    distrito_m2o = compania.l10n_cr_ubicacion_distrito_id
    barrio_m2o = compania.l10n_cr_barrio_id
    if provincia_m2o and canton_m2o and distrito_m2o:
        return {
            "provincia": codigo_xml_provincia_cr(provincia_m2o.codigo),
            "canton": codigo_xml_canton_cr(canton_m2o.codigo),
            "distrito": codigo_xml_distrito_cr(distrito_m2o.codigo),
            "barrio": (barrio_m2o.codigo or "").strip() if barrio_m2o else "",
        }
    return {
        "provincia": codigo_xml_provincia_cr((compania.l10n_cr_provincia or "1").strip()),
        "canton": codigo_xml_canton_cr((compania.l10n_cr_canton or "01").strip()),
        "distrito": codigo_xml_distrito_cr((compania.l10n_cr_distrito or "01").strip()),
        "barrio": (compania.l10n_cr_barrio or "").strip(),
    }


def _validar_ubicacion_emisor(compania) -> None:
    if not compania.l10n_cr_ubicacion_distrito_id:
        raise UserError(
            _(
                "Configure la ubicación del emisor (Provincia, Cantón y Distrito) en "
                "AE360 FE → Emisor, usando el catálogo oficial."
            )
        )


def _ubicacion_xml(
    padre: ET.Element,
    provincia: str,
    canton: str,
    distrito: str,
    barrio: str | None,
    otras_senas: str,
) -> None:
    ubicacion = ET.SubElement(padre, "Ubicacion")
    _subelemento_texto(ubicacion, "Provincia", provincia)
    _subelemento_texto(ubicacion, "Canton", canton)
    _subelemento_texto(ubicacion, "Distrito", distrito)
    if barrio:
        _subelemento_texto(ubicacion, "Barrio", barrio[:5])
    _subelemento_texto(ubicacion, "OtrasSenas", (otras_senas or "N/A")[:250])


def _emisor_xml(compania, partner_compania) -> ET.Element:
    emisor = ET.Element("Emisor")
    nombre = (compania.name or "Emisor").strip()
    if len(nombre) < 5:
        nombre = nombre.ljust(5, "-")
    _subelemento_texto(emisor, "Nombre", nombre[:100])
    identificacion = ET.SubElement(emisor, "Identificacion")
    tipo_emisor = (compania.l10n_cr_fe_cedula_tipo or "02").strip()[:2]
    numero_emisor = numero_identificacion_para_comprobante(compania.vat or "", tipo_emisor)
    if tipo_emisor != "02":
        numero_emisor = numero_emisor[:12]
    _subelemento_texto(identificacion, "Tipo", tipo_emisor)
    _subelemento_texto(identificacion, "Numero", numero_emisor)
    ubicacion = _codigos_ubicacion_emisor(compania)
    _ubicacion_xml(
        emisor,
        ubicacion["provincia"],
        ubicacion["canton"],
        ubicacion["distrito"],
        ubicacion["barrio"] or None,
        (partner_compania.street or partner_compania.city or "Costa Rica")[:250],
    )
    telefono = _solo_digitos(partner_compania.phone or partner_compania.mobile or "")
    if telefono:
        tel = ET.SubElement(emisor, "Telefono")
        _subelemento_texto(tel, "CodigoPais", "506")
        _subelemento_texto(tel, "NumTelefono", telefono[:20])
    correo = (partner_compania.email or compania.email or "").strip()
    _subelemento_texto(emisor, "CorreoElectronico", (correo or "noreply@empresa.cr")[:160])
    return emisor


def _numero_identificacion_receptor(partner) -> str:
    tipo = (partner.l10n_cr_cedula_tipo or "02").strip()[:2]
    if tipo == "06":
        return (partner.vat or "").strip()[:20]
    if tipo == "02":
        return numero_identificacion_para_comprobante(partner.vat or "", "02")
    return _solo_digitos(partner.vat or "")[:12]


def _receptor_xml(partner, tipo_doc: str = "FE") -> ET.Element | None:
    """Nodo Receptor. En TE es opcional; Hacienda -409 prohíbe Identificacion tipo 06."""
    if not partner:
        if tipo_doc == "TE":
            return None
        raise UserError(_("La factura debe tener un cliente (receptor)."))

    if tipo_doc == "TE" and partner.l10n_cr_fe_es_consumidor_final():
        return None

    numero = _numero_identificacion_receptor(partner)
    tipo_id = (partner.l10n_cr_cedula_tipo or "02").strip()[:2]
    if tipo_doc == "TE" and tipo_id == "06":
        return None

    receptor = ET.Element("Receptor")
    nombre = (partner.commercial_company_name or partner.name or "Cliente").strip()
    if len(nombre) < 3:
        nombre = nombre.ljust(3, "-")
    _subelemento_texto(receptor, "Nombre", nombre[:100])

    if tipo_id != "06" and (tipo_doc != "TE" or numero):
        identificacion = ET.SubElement(receptor, "Identificacion")
        _subelemento_texto(identificacion, "Tipo", tipo_id)
        if tipo_doc != "TE" and len(numero) < 9:
            raise UserError(_("El receptor debe tener identificación fiscal válida (VAT)."))
        if numero:
            _subelemento_texto(identificacion, "Numero", numero)

    if (partner.l10n_cr_provincia or "").strip():
        _ubicacion_xml(
            receptor,
            (partner.l10n_cr_provincia or "1").strip(),
            (partner.l10n_cr_canton or "01").strip(),
            (partner.l10n_cr_distrito or "01").strip(),
            (partner.l10n_cr_barrio or "").strip() or None,
            (partner.street or partner.city or "Costa Rica")[:250],
        )
    if partner.email:
        _subelemento_texto(receptor, "CorreoElectronico", partner.email.strip()[:160])
    return receptor


def _identificacion_receptor_api(partner, tipo_validacion: str) -> tuple[str, str]:
    if not partner:
        return "06", "000000000"
    if tipo_validacion == "TE" and partner.l10n_cr_fe_es_consumidor_final():
        return "06", _solo_digitos(partner.vat or "") or "000000000"
    tipo = (partner.l10n_cr_cedula_tipo or "02").strip()[:2]
    numero = _numero_identificacion_receptor(partner)
    if tipo == "06":
        return "06", _solo_digitos(numero) or "000000000"
    if tipo == "02":
        return tipo, numero or "0000000000"
    return tipo, _solo_digitos(numero) or "000000000"


def _lineas_producto(movimiento):
    return movimiento.invoice_line_ids.filtered(lambda linea: linea.display_type == "product")


def _cabys_linea(linea) -> str:
    codigo = (linea.product_id.l10n_cr_cabys or "").strip()
    if len(codigo) == 13 and codigo.isdigit():
        return codigo
    raise UserError(
        _("La línea «%s» no tiene código CABYS de 13 dígitos en el producto.")
        % (linea.name or linea.product_id.display_name)
    )


def _agregar_detalle_servicio(
    raiz: ET.Element,
    movimiento,
    config: dict[str, Any],
) -> tuple[Decimal, Decimal, Decimal, Decimal, Decimal, Decimal, dict[ClaveDesgloseImpuesto, Decimal]]:
    lineas = _lineas_producto(movimiento)
    if not lineas:
        raise UserError(_("El comprobante no tiene líneas de producto para el XML FE."))

    detalle = ET.SubElement(raiz, "DetalleServicio")
    tipo_fe = config["tipo_validacion_fe"]
    total_serv_grav = total_serv_exento = Decimal("0")
    total_merc_grav = total_merc_exento = Decimal("0")
    total_descuentos = Decimal("0")
    total_impuesto = Decimal("0")
    acumulador_desglose: dict[ClaveDesgloseImpuesto, Decimal] = {}

    for indice, linea in enumerate(lineas, start=1):
        plantilla = linea.product_id.product_tmpl_id
        cantidad = Decimal(str(linea.quantity or 0))
        precio_unitario = Decimal(str(linea.price_unit or 0))
        subtotal = Decimal(str(linea.price_subtotal or 0))
        bruto = cantidad * precio_unitario
        descuento = max(Decimal("0"), bruto - subtotal)

        linea_xml = ET.SubElement(detalle, "LineaDetalle")
        _subelemento_texto(linea_xml, "NumeroLinea", indice)
        _subelemento_texto(linea_xml, "CodigoCABYS", _cabys_linea(linea))

        codigo_producto = (linea.product_id.default_code or "").strip()
        tipo_codigo = (plantilla.l10n_cr_tipo_codigo_producto or "01").strip()
        if codigo_producto:
            cod_com = ET.SubElement(linea_xml, "CodigoComercial")
            _subelemento_texto(cod_com, "Tipo", tipo_codigo[:2])
            _subelemento_texto(cod_com, "Codigo", codigo_producto[:20])

        unidad = (plantilla.l10n_cr_unidad_medida or "Sp").strip()[:5]
        _subelemento_texto(linea_xml, "Cantidad", formato_monto_xml_cr(cantidad))
        _subelemento_texto(linea_xml, "UnidadMedida", unidad)
        if movimiento.l10n_cr_tipo_transaccion and tipo_fe != "TE":
            _subelemento_texto(
                linea_xml,
                "TipoTransaccion",
                str(movimiento.l10n_cr_tipo_transaccion).strip()[:2],
            )

        descripcion = (linea.name or linea.product_id.display_name or "Producto").strip()
        _subelemento_texto(linea_xml, "Detalle", descripcion[:200])
        _subelemento_texto(linea_xml, "PrecioUnitario", formato_monto_xml_cr(precio_unitario))
        _subelemento_texto(linea_xml, "MontoTotal", formato_monto_xml_cr(bruto))

        if descuento > Decimal("0"):
            nodo_desc = ET.SubElement(linea_xml, "Descuento")
            _subelemento_texto(nodo_desc, "MontoDescuento", formato_monto_xml_cr(descuento))
            cod_desc = (linea.l10n_cr_tipo_descuento or "07").strip()[:2]
            _subelemento_texto(nodo_desc, "CodigoDescuento", cod_desc)
            total_descuentos += descuento

        _subelemento_texto(linea_xml, "SubTotal", formato_monto_xml_cr(subtotal))
        _subelemento_texto(linea_xml, "BaseImponible", formato_monto_xml_cr(subtotal))

        impuesto_neto = agregar_impuestos_y_cierre_linea_detalle(
            linea_xml,
            linea,
            subtotal,
            tipo_validacion_fe=tipo_fe,
            acumulador_desglose=acumulador_desglose,
        )
        total_impuesto += impuesto_neto

        es_servicio = unidad in _SERVICIOS_UNIDAD
        gravado = bool(linea.tax_ids.filtered(lambda t: t.amount_type != "group"))
        if es_servicio:
            if gravado:
                total_serv_grav += subtotal
            else:
                total_serv_exento += subtotal
        elif gravado:
            total_merc_grav += subtotal
        else:
            total_merc_exento += subtotal

    return (
        total_serv_grav,
        total_serv_exento,
        total_merc_grav,
        total_merc_exento,
        total_descuentos,
        total_impuesto,
        acumulador_desglose,
    )


def _agregar_resumen_factura(
    raiz: ET.Element,
    movimiento,
    totales: tuple[Decimal, Decimal, Decimal, Decimal, Decimal, Decimal, dict],
) -> None:
    (
        total_serv_grav,
        total_serv_exento,
        total_merc_grav,
        total_merc_exento,
        total_descuentos,
        total_impuesto,
        acumulador_desglose,
    ) = totales

    resumen = ET.SubElement(raiz, "ResumenFactura")
    moneda = ET.SubElement(resumen, "CodigoTipoMoneda")
    codigo_moneda = (movimiento.currency_id.name or "CRC").strip()
    _subelemento_texto(moneda, "CodigoMoneda", codigo_moneda)
    _subelemento_texto(moneda, "TipoCambio", formato_monto_xml_cr(_tipo_cambio_xml(movimiento)))

    if total_serv_grav:
        _subelemento_texto(resumen, "TotalServGravados", formato_monto_xml_cr(total_serv_grav))
    if total_serv_exento:
        _subelemento_texto(resumen, "TotalServExentos", formato_monto_xml_cr(total_serv_exento))
    if total_merc_grav:
        _subelemento_texto(resumen, "TotalMercanciasGravadas", formato_monto_xml_cr(total_merc_grav))
    if total_merc_exento:
        _subelemento_texto(resumen, "TotalMercanciasExentas", formato_monto_xml_cr(total_merc_exento))

    total_gravado = total_serv_grav + total_merc_grav
    total_exento = total_serv_exento + total_merc_exento
    if total_gravado:
        _subelemento_texto(resumen, "TotalGravado", formato_monto_xml_cr(total_gravado))
    if total_exento:
        _subelemento_texto(resumen, "TotalExento", formato_monto_xml_cr(total_exento))

    total_venta = total_gravado + total_exento
    _subelemento_texto(resumen, "TotalVenta", formato_monto_xml_cr(total_venta))
    if total_descuentos:
        _subelemento_texto(resumen, "TotalDescuentos", formato_monto_xml_cr(total_descuentos))
    total_venta_neta = total_venta - total_descuentos
    _subelemento_texto(resumen, "TotalVentaNeta", formato_monto_xml_cr(total_venta_neta))
    if total_impuesto:
        _subelemento_texto(resumen, "TotalImpuesto", formato_monto_xml_cr(total_impuesto))
    agregar_total_desglose_impuesto_resumen(resumen, acumulador_desglose)

    medio = (movimiento.l10n_cr_medio_pago or "01").strip()[:2]
    nodo_medio = ET.SubElement(resumen, "MedioPago")
    _subelemento_texto(nodo_medio, "TipoMedioPago", medio)
    _subelemento_texto(
        nodo_medio,
        "TotalMedioPago",
        formato_monto_xml_cr(Decimal(str(movimiento.amount_total or 0))),
    )
    _subelemento_texto(
        resumen,
        "TotalComprobante",
        formato_monto_xml_cr(Decimal(str(movimiento.amount_total or 0))),
    )


def _agregar_informacion_referencia(raiz: ET.Element, movimiento, obligatoria: bool) -> None:
    numero = (movimiento.l10n_cr_fe_ref_numero or "").strip()
    fecha_ref = movimiento.l10n_cr_fe_ref_fecha
    codigo_ref = (movimiento.l10n_cr_codigo_referencia or "").strip()
    tipo_doc = (movimiento.l10n_cr_tipo_doc_referencia or "01").strip()
    razon = (movimiento.ref or movimiento.name or "").strip()

    if movimiento.move_type == "out_refund" and movimiento.reversed_entry_id:
        origen = movimiento.reversed_entry_id
        numero = numero or (origen.l10n_cr_fe_clave or origen.l10n_cr_fe_consecutivo or origen.name or "")
        fecha_ref = fecha_ref or origen.invoice_date or origen.date
    elif getattr(movimiento, "debit_origin_id", None):
        origen = movimiento.debit_origin_id
        numero = numero or (origen.l10n_cr_fe_clave or origen.l10n_cr_fe_consecutivo or origen.name or "")
        fecha_ref = fecha_ref or origen.invoice_date or origen.date

    if not numero:
        if obligatoria:
            raise UserError(_("Falta InformacionReferencia/Numero para este tipo de comprobante."))
        return

    referencia = ET.SubElement(raiz, "InformacionReferencia")
    _subelemento_texto(referencia, "TipoDocIR", tipo_doc[:2])
    _subelemento_texto(referencia, "Numero", str(numero)[:50])
    _subelemento_texto(referencia, "FechaEmisionIR", _fecha_referencia_iso(fecha_ref))
    if codigo_ref:
        _subelemento_texto(referencia, "Codigo", codigo_ref[:2])
    if razon:
        _subelemento_texto(referencia, "Razon", razon[:180])


def _construir_xml_comprobante(
    movimiento,
    *,
    clave: str,
    consecutivo: str,
    fecha_emision_iso: str,
) -> tuple[bytes, str]:
    compania = movimiento.company_id.sudo()
    partner = movimiento.partner_id.commercial_partner_id
    partner_compania = compania.partner_id
    tipo_doc = (movimiento.l10n_cr_fe_tipo_comprobante or "").strip()

    if tipo_doc not in _TIPOS_EMISION_AUTOMATICA:
        raise UserError(
            _("Tipo de comprobante FE «%s» no soportado en emisión automática (01, 02, 03 o 04).")
            % tipo_doc
        )
    config = _CONFIG_TIPO_COMPROBANTE[tipo_doc]
    tipo_validacion = config["tipo_validacion_fe"]

    etiqueta_raiz = config["etiqueta_raiz"]
    raiz = ET.Element(etiqueta_raiz)
    raiz.set("xmlns", config["namespace"])

    _subelemento_texto(raiz, "Clave", clave)
    _subelemento_texto(raiz, "ProveedorSistemas", PROVEEDOR_SISTEMAS)

    actividad_emisor = compania.l10n_cr_fe_codigo_actividad_emisor_xml() or "000000"
    if config.get("codigo_actividad_emisor") or actividad_emisor != "000000":
        _subelemento_texto(raiz, "CodigoActividadEmisor", actividad_emisor[:6])

    actividad_receptor = (partner.l10n_cr_actividad or "").strip()
    if config.get("codigo_actividad_receptor_opcional") and actividad_receptor:
        _subelemento_texto(raiz, "CodigoActividadReceptor", actividad_receptor[:6])

    _subelemento_texto(raiz, "NumeroConsecutivo", consecutivo)
    _subelemento_texto(raiz, "FechaEmision", fecha_emision_iso)
    _validar_ubicacion_emisor(compania)
    raiz.append(_emisor_xml(compania, partner_compania))
    nodo_receptor = _receptor_xml(partner, tipo_doc=tipo_validacion)
    if nodo_receptor is not None:
        raiz.append(nodo_receptor)

    condicion = (movimiento.l10n_cr_condicion_venta or "01").strip()[:2]
    _subelemento_texto(raiz, "CondicionVenta", condicion)

    totales = _agregar_detalle_servicio(raiz, movimiento, config)
    _agregar_resumen_factura(raiz, movimiento, totales)
    _agregar_informacion_referencia(
        raiz,
        movimiento,
        obligatoria=bool(config.get("informacion_referencia_obligatoria")),
    )
    agregar_nodo_otros_comprobante(raiz, movimiento)

    xml_bytes = (
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        + ET.tostring(raiz, encoding="utf-8", xml_declaration=False)
    )
    return xml_bytes, etiqueta_raiz


def _generar_clave_y_consecutivo(movimiento, compania, tipo_doc: str) -> tuple[str, str]:
    sucursal_rec, caja_rec = movimiento._l10n_cr_fe_resolver_sucursal_caja()
    numero_secuencial = compania._l10n_cr_fe_next_sequence(tipo_doc, caja=caja_rec)
    generador = KeyGenerator()
    situacion = (movimiento.l10n_cr_fe_situacion_comprobante or "1").strip()[:1]
    if situacion not in {"1", "2", "3"}:
        situacion = "1"
    clave, consecutivo = generador.generar(
        compania.vat or "",
        tipo_doc,
        int(numero_secuencial),
        sucursal=int(sucursal_rec.numero or 1),
        terminal=int(caja_rec.numero or 1),
        tipo_cedula_emisor=(compania.l10n_cr_fe_cedula_tipo or "02"),
        situacion=situacion,
    )
    return clave, consecutivo


def _firmar_xml(xml_bytes: bytes, compania) -> bytes:
    p12 = compania._l10n_cr_fe_certificado_raw_para_crypto()
    if not p12:
        raise UserError(_("Configure el certificado .p12 de la compañía antes de emitir."))
    pin = compania.l10n_cr_fe_pin_certificado or ""
    firmador = XMLSigner.from_p12_bytes(p12, pin)
    return firmador.firmar(xml_bytes)


def _validar_xml_emision(
    xml_bytes: bytes,
    etiqueta_raiz: str,
    movimiento,
    *,
    solo_reglas: bool = False,
    solo_xsd: bool = False,
) -> None:
    compania = movimiento.company_id
    if not compania.l10n_cr_fe_validar_xml_xsd:
        return
    contexto = movimiento.env["ae360.fe.validacion.contexto"].construir_contexto_validacion_fe_v44()
    if not solo_xsd:
        validar_reglas_hacienda_comprobante_v44(
            xml_bytes,
            etiqueta_raiz,
            contexto_validacion_fe=contexto,
        )
    if not solo_reglas:
        validar_esquema_xsd_comprobante_v44(xml_bytes, etiqueta_raiz)


def _actualizar_estado_tras_envio(movimiento, respuesta, clave: str, consecutivo: str) -> str:
    ind = getattr(respuesta, "ind_estado", "") or ""
    mensaje = (getattr(respuesta, "mensaje_hacienda", None) or "").strip()
    resumen = movimiento._l10n_cr_fe_resumen_mensaje_hacienda_corto(respuesta)

    if getattr(respuesta, "estado_http", 0) == 0:
        movimiento._l10n_cr_fe_registrar_fallo_previo_envio(mensaje or _("Sin conexión con Hacienda."))
        return movimiento.l10n_cr_fe_estado

    if ind == "rechazado" or (not getattr(respuesta, "exitoso", False) and ind):
        estado = "rechazado"
    elif getattr(respuesta, "exitoso", False):
        estado = mapear_ind_estado_hacienda_a_fe(ind) or "enviado"
    else:
        estado = mapear_ind_estado_hacienda_a_fe(ind) or "pendiente"

    movimiento.write(
        {
            "l10n_cr_fe_clave": clave,
            "l10n_cr_fe_consecutivo": consecutivo,
            "l10n_cr_fe_estado": estado,
            "l10n_cr_fe_fecha_envio": fields.Datetime.now(),
            "l10n_cr_fe_mensaje_hacienda": (resumen or mensaje)[:10000],
        }
    )
    return estado


def _post_emision_pdf_y_correo(movimiento) -> None:
    if movimiento.env.context.get("l10n_cr_fe_emision_lote"):
        return
    try:
        movimiento._l10n_cr_fe_generar_y_guardar_pdf_tras_emision()
    except Exception as exc:  # noqa: BLE001
        _logger.warning("ae360_fe: PDF tras emisión (move %s): %s", movimiento.id, exc)
    movimiento._l10n_cr_fe_marcar_correo_pendiente_tras_emision()
    try:
        movimiento._l10n_cr_fe_enviar_correo_comprobante()
    except Exception as exc:  # noqa: BLE001
        _logger.warning("ae360_fe: correo tras emisión (move %s): %s", movimiento.id, exc)


def _emitir_comprobante_fe(movimiento, pasos: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Núcleo de emisión. Con ``pasos`` devuelve dict para el panel FE."""
    movimiento.ensure_one()
    es_seguimiento = pasos is not None
    if not es_seguimiento:
        pasos = []
    else:
        from .emision_fe_seguimiento import marcar_paso

    def _fallo(paso_id: str, mensaje: str) -> dict[str, Any]:
        movimiento._l10n_cr_fe_registrar_fallo_previo_envio(mensaje)
        if es_seguimiento:
            from .emision_fe_seguimiento import fallar

            return fallar(paso_id, mensaje, pasos, movimiento=movimiento)
        raise UserError(mensaje)

    compania = movimiento.company_id.sudo()
    if not compania.l10n_cr_fe_habilitado:
        return _fallo("validar", _("La facturación electrónica no está habilitada en la compañía."))

    if not movimiento._l10n_cr_fe_cumple_condicion_pago_emision():
        mensaje = (
            _(
                "La NC debe estar registrada y vinculada a la factura original "
                "(no use «Pagar» salvo devolución en efectivo)."
            )
            if movimiento.move_type == "out_refund"
            else _("El documento debe estar publicado y pagado.")
        )
        if not es_seguimiento:
            return {}
        return _fallo("validar", mensaje)

    tipo_doc = (movimiento.l10n_cr_fe_tipo_comprobante or "").strip()
    if tipo_doc not in _TIPOS_EMISION_AUTOMATICA:
        if not es_seguimiento:
            return {}
        return _fallo(
            "validar",
            _("Tipo de comprobante «%s» no admite emisión automática.") % (tipo_doc or "—"),
        )

    if movimiento.l10n_cr_fe_estado in _ESTADOS_BLOQUEAN_EMISION:
        if not es_seguimiento:
            return {}
        return _fallo(
            "validar",
            _("El comprobante ya fue enviado o finalizado (estado: %s).")
            % movimiento.l10n_cr_fe_estado,
        )

    if movimiento.move_type == "out_refund":
        movimiento._l10n_cr_fe_validar_informacion_referencia_nc_nd()

    if es_seguimiento:
        marcar_paso(pasos, "validar", "done", _("Documento y compañía listos."))

    clave, consecutivo = _generar_clave_y_consecutivo(movimiento, compania, tipo_doc)
    fecha_emision_iso = _fecha_emision_iso(movimiento)
    xml_texto = ""
    etiqueta_raiz = ""

    try:
        xml_bytes, etiqueta_raiz = _construir_xml_comprobante(
            movimiento,
            clave=clave,
            consecutivo=consecutivo,
            fecha_emision_iso=fecha_emision_iso,
        )
        xml_texto = xml_bytes.decode("utf-8", errors="replace")
    except UserError as exc:
        return _fallo("xml", str(exc))
    except Exception as exc:  # noqa: BLE001
        return _fallo("xml", _("Error construyendo XML: %s") % exc)

    if es_seguimiento:
        marcar_paso(pasos, "xml", "done", _("XML generado (%s).") % etiqueta_raiz)

    try:
        _validar_xml_emision(xml_bytes, etiqueta_raiz, movimiento, solo_reglas=True)
    except ErrorValidacionReglasHacienda as exc:
        return _fallo("xsd", str(exc))
    except Exception as exc:  # noqa: BLE001
        return _fallo("xsd", _("Validación de reglas Hacienda: %s") % exc)

    if es_seguimiento:
        marcar_paso(pasos, "xsd", "done", _("Reglas Hacienda OK."))

    try:
        xml_firmado = _firmar_xml(xml_bytes, compania)
    except Exception as exc:  # noqa: BLE001
        return _fallo("firmar", _("Error firmando XML: %s") % exc)

    try:
        _validar_xml_emision(xml_firmado, etiqueta_raiz, movimiento, solo_xsd=True)
    except Exception as exc:  # noqa: BLE001
        return _fallo("xsd", _("Validación XSD del XML firmado: %s") % exc)

    if es_seguimiento:
        marcar_paso(pasos, "firmar", "done", _("XML firmado."))

    partner = movimiento.partner_id.commercial_partner_id
    tipo_receptor, numero_receptor = _identificacion_receptor_api(
        partner, _CONFIG_TIPO_COMPROBANTE[tipo_doc]["tipo_validacion_fe"]
    )
    xml_texto = xml_firmado.decode("utf-8", errors="replace")
    xml_b64 = XMLSigner.a_base64(xml_firmado)

    cliente = HaciendaClient(
        usuario=compania.l10n_cr_fe_usuario_atv or "",
        contrasena=compania.l10n_cr_fe_contrasena_atv or "",
        ambiente=compania.l10n_cr_fe_ambiente or "staging",
        timeout=int(compania.l10n_cr_fe_timeout or 30),
        cookie_header=compania.l10n_cr_fe_waf_cookie or "",
    )
    respuesta = cliente.enviar(
        clave=clave,
        fecha_emision=fecha_emision_iso,
        emisor_cedula_tipo=(compania.l10n_cr_fe_cedula_tipo or "02"),
        emisor_cedula_numero=compania.vat or "",
        receptor_cedula_tipo=tipo_receptor,
        receptor_cedula_numero=numero_receptor,
        xml_b64=xml_b64,
        move_factura=movimiento,
        xml_texto_envio_hacienda=xml_texto,
    )

    estado_final = _actualizar_estado_tras_envio(movimiento, respuesta, clave, consecutivo)
    if estado_final in ("rechazado", "pendiente") or not getattr(respuesta, "exitoso", False):
        mensaje_hacienda = (getattr(respuesta, "mensaje_hacienda", None) or "").strip()
        return _fallo(
            "hacienda",
            mensaje_hacienda or _("Hacienda rechazó o no recibió el comprobante."),
        )

    if es_seguimiento:
        marcar_paso(pasos, "hacienda", "done", _("Enviado a Hacienda (%s).") % estado_final)

    if not movimiento.env.context.get("l10n_cr_fe_emision_lote"):
        movimiento._l10n_cr_fe_esperar_y_consultar_respuesta()
        estado_final = movimiento.l10n_cr_fe_estado or estado_final

    _post_emision_pdf_y_correo(movimiento)
    pdf_b64 = movimiento.l10n_cr_fe_pdf_factura_electronica or ""

    if es_seguimiento:
        marcar_paso(
            pasos,
            "pdf",
            "done",
            _("PDF %s.") % (_("generado") if pdf_b64 else _("omitido o pendiente")),
        )

    return {
        "success": True,
        "mensaje_error": "",
        "pasos": pasos,
        "xml_envio": xml_texto,
        "pdf_base64": pdf_b64,
        "consecutivo": consecutivo,
        "clave": clave,
        "estado_final": estado_final,
    }


def emitir_factura_electronica_venta_pagada(movimiento) -> None:
    """Emite FE/ND/NC/TE para una venta pagada (factura o NC registrada)."""
    movimiento.ensure_one()
    if not movimiento._l10n_cr_fe_cumple_condicion_pago_emision():
        return
    if movimiento.l10n_cr_fe_estado in _ESTADOS_BLOQUEAN_EMISION:
        return
    tipo = (movimiento.l10n_cr_fe_tipo_comprobante or "").strip()
    if tipo not in _TIPOS_EMISION_AUTOMATICA:
        return
    _emitir_comprobante_fe(movimiento, pasos=None)
