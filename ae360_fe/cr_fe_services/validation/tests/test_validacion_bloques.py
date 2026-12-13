# -*- coding: utf-8 -*-
"""Happy-path and catalog tests for encabezado, referencia and resumen validators."""

from odoo.tests import tagged
from odoo.tests.common import BaseCase

from odoo.addons.ae360_fe.cr_fe_services.validation._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
)
from odoo.addons.ae360_fe.cr_fe_services.validation.validacion_encabezado_hacienda_cr import (
    aplicar_validacion_encabezado_tabla_v44,
)
from odoo.addons.ae360_fe.cr_fe_services.validation.validacion_consecutivo_hacienda_cr import (
    aplicar_validacion_consecutivo_v44,
)
from odoo.addons.ae360_fe.cr_fe_services.validation.validacion_informacion_referencia_hacienda_cr import (
    aplicar_validacion_informacion_referencia_v44,
)
from odoo.addons.ae360_fe.cr_fe_services.validation.validacion_numero_identificacion_hacienda_cr import (
    validar_numero_por_tipo_identificacion,
)
from odoo.addons.ae360_fe.cr_fe_services.validation.validacion_otros_hacienda_cr import (
    aplicar_validacion_otros_v44,
)
from odoo.addons.ae360_fe.cr_fe_services.validation.validacion_resumen_factura_hacienda_cr import (
    aplicar_validacion_resumen_factura_v44,
)
from odoo.addons.ae360_fe.cr_fe_services.validation.tests.helpers import xml_desde_fragmento


@tagged("post_install", "-at_install", "ae360_fe_validation")
class TestValidacionBloquesV44(BaseCase):
    def test_validar_numero_cedula_fisica(self):
        validar_numero_por_tipo_identificacion("123456789", "01", "FE", prefijo_campo="Receptor")

    def test_validar_numero_cedula_fisica_invalida(self):
        with self.assertRaises(ErrorValidacionReglasHacienda):
            validar_numero_por_tipo_identificacion("012345678", "01", "FE", prefijo_campo="Receptor")

    def test_encabezado_fe_clave_valida(self):
        clave = "50601010100010123456789012345678901234567890123456"
        cuerpo = (
            f"<Clave>{clave}</Clave>"
            "<CodigoActividadEmisor>123456</CodigoActividadEmisor>"
            "<ProveedorSistemas>3101234567</ProveedorSistemas>"
        )
        raiz = xml_desde_fragmento("FacturaElectronica", cuerpo)
        aplicar_validacion_encabezado_tabla_v44(raiz)

    def test_informacion_referencia_nc_obligatoria(self):
        raiz = xml_desde_fragmento("NotaCreditoElectronica", "")
        with self.assertRaises(ErrorValidacionReglasHacienda):
            aplicar_validacion_informacion_referencia_v44(raiz)

    def test_informacion_referencia_nc_happy_path(self):
        cuerpo = (
            "<InformacionReferencia>"
            "<TipoDocIR>01</TipoDocIR>"
            "<Numero>50601010100010123456789012345678901234567890123456</Numero>"
            "<FechaEmisionIR>2024-06-01T08:00:00-06:00</FechaEmisionIR>"
            "<Codigo>01</Codigo>"
            "<Razon>Anula documento de referencia por error</Razon>"
            "</InformacionReferencia>"
        )
        raiz = xml_desde_fragmento("NotaCreditoElectronica", cuerpo)
        aplicar_validacion_informacion_referencia_v44(raiz)

    def test_informacion_referencia_tipo_13_permite_campos_omitidos(self):
        cuerpo = (
            "<InformacionReferencia>"
            "<TipoDocIR>13</TipoDocIR>"
            "<FechaEmisionIR>2024-06-01T08:00:00-06:00</FechaEmisionIR>"
            "</InformacionReferencia>"
        )
        raiz = xml_desde_fragmento("FacturaElectronica", cuerpo)
        aplicar_validacion_informacion_referencia_v44(raiz)

    def test_resumen_factura_totales_coherentes(self):
        cuerpo = (
            "<CondicionVenta>02</CondicionVenta>"
            "<ResumenFactura>"
            "<CodigoTipoMoneda><CodigoMoneda>CRC</CodigoMoneda><TipoCambio>1</TipoCambio></CodigoTipoMoneda>"
            "<TotalServGravados>100.00000</TotalServGravados>"
            "<TotalGravado>100.00000</TotalGravado>"
            "<TotalVenta>100.00000</TotalVenta>"
            "<TotalVentaNeta>100.00000</TotalVentaNeta>"
            "<TotalComprobante>113.00000</TotalComprobante>"
            "<TotalImpuesto>13.00000</TotalImpuesto>"
            "</ResumenFactura>"
        )
        raiz = xml_desde_fragmento("FacturaElectronica", cuerpo)
        aplicar_validacion_resumen_factura_v44(raiz)

    def test_otros_rep_no_aplica(self):
        raiz = xml_desde_fragmento("ReciboElectronicoPago", "<Otros><OtroTexto>texto</OtroTexto></Otros>")
        with self.assertRaises(ErrorValidacionReglasHacienda):
            aplicar_validacion_otros_v44(raiz)

    def test_consecutivo_tipo_documento_no_coincide(self):
        cuerpo = (
            "<Clave>50601010100010100000000010000000001110000000123456</Clave>"
            "<NumeroConsecutivo>00100000001100000001</NumeroConsecutivo>"
        )
        raiz = xml_desde_fragmento("FacturaElectronica", cuerpo)
        with self.assertRaises(ErrorValidacionReglasHacienda):
            aplicar_validacion_consecutivo_v44(raiz)

    def test_consecutivo_happy_path_estructura_nota_3(self):
        cuerpo = (
            "<Clave>50601010100010100000000100000000011010000000123456</Clave>"
            "<NumeroConsecutivo>00100000001000000011</NumeroConsecutivo>"
        )
        raiz = xml_desde_fragmento("ReciboElectronicoPago", cuerpo)
        aplicar_validacion_consecutivo_v44(raiz)
