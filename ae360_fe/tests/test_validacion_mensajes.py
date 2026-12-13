# -*- coding: utf-8 -*-
"""Pruebas de reglas adicionales para MensajeReceptor/MensajeHacienda (pp. 61–64)."""

from odoo.tests import tagged
from odoo.tests.common import BaseCase

from odoo.addons.ae360_fe.cr_fe_services.validation._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
)
from odoo.addons.ae360_fe.cr_fe_services.validation.tests.helpers import xml_desde_fragmento
from odoo.addons.ae360_fe.cr_fe_services.validation.validacion_mensaje_hacienda_hacienda_cr import (
    aplicar_validacion_mensaje_hacienda_v44,
)
from odoo.addons.ae360_fe.cr_fe_services.validation.validacion_mensaje_receptor_hacienda_cr import (
    aplicar_validacion_mensaje_receptor_v44,
)


@tagged("post_install", "-at_install", "ae360_fe_validation")
class TestValidacionMensajesV44(BaseCase):
    def test_mensaje_receptor_rechazo_requiere_detalle(self):
        cuerpo = (
            "<FechaEmisionDoc>2026-01-01T10:00:00-06:00</FechaEmisionDoc>"
            "<Mensaje>3</Mensaje>"
            "<TotalFactura>100.00000</TotalFactura>"
        )
        raiz = xml_desde_fragmento("MensajeReceptor", cuerpo)
        with self.assertRaises(ErrorValidacionReglasHacienda):
            aplicar_validacion_mensaje_receptor_v44(raiz)

    def test_mensaje_receptor_happy_path(self):
        cuerpo = (
            "<FechaEmisionDoc>2026-01-01T10:00:00-06:00</FechaEmisionDoc>"
            "<Mensaje>2</Mensaje>"
            "<DetalleMensaje>Aceptación parcial por ajuste de impuesto</DetalleMensaje>"
            "<MontoTotalImpuesto>13.00000</MontoTotalImpuesto>"
            "<CondicionImpuesto>01</CondicionImpuesto>"
            "<MontoTotalImpuestoAcreditar>6.50000</MontoTotalImpuestoAcreditar>"
            "<MontoTotalDeGastoAplicable>93.50000</MontoTotalDeGastoAplicable>"
            "<TotalFactura>100.00000</TotalFactura>"
        )
        raiz = xml_desde_fragmento("MensajeReceptor", cuerpo)
        aplicar_validacion_mensaje_receptor_v44(raiz)

    def test_mensaje_hacienda_requiere_pares_receptor(self):
        cuerpo = (
            "<NombreEmisor>Proveedor Demo</NombreEmisor>"
            "<TipoIdentificacionEmisor>02</TipoIdentificacionEmisor>"
            "<NumeroCedulaEmisor>3101234567</NumeroCedulaEmisor>"
            "<TipoIdentificacionReceptor>01</TipoIdentificacionReceptor>"
            "<Mensaje>1</Mensaje>"
            "<EstadoMensaje>aceptado</EstadoMensaje>"
            "<DetalleMensaje>Comprobante aceptado</DetalleMensaje>"
            "<TotalFactura>100.00000</TotalFactura>"
        )
        raiz = xml_desde_fragmento("MensajeHacienda", cuerpo)
        with self.assertRaises(ErrorValidacionReglasHacienda):
            aplicar_validacion_mensaje_hacienda_v44(raiz)

    def test_mensaje_hacienda_happy_path(self):
        cuerpo = (
            "<NombreEmisor>Proveedor Demo</NombreEmisor>"
            "<TipoIdentificacionEmisor>02</TipoIdentificacionEmisor>"
            "<NumeroCedulaEmisor>3101234567</NumeroCedulaEmisor>"
            "<NombreReceptor>Cliente Demo</NombreReceptor>"
            "<TipoIdentificacionReceptor>01</TipoIdentificacionReceptor>"
            "<NumeroCedulaReceptor>123456789</NumeroCedulaReceptor>"
            "<Mensaje>1</Mensaje>"
            "<EstadoMensaje>aceptado</EstadoMensaje>"
            "<DetalleMensaje>Comprobante aceptado por Hacienda</DetalleMensaje>"
            "<MontoTotalImpuesto>13.00000</MontoTotalImpuesto>"
            "<TotalFactura>113.00000</TotalFactura>"
        )
        raiz = xml_desde_fragmento("MensajeHacienda", cuerpo)
        aplicar_validacion_mensaje_hacienda_v44(raiz)
