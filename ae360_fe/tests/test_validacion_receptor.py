# -*- coding: utf-8 -*-
"""Regression tests for validacion_receptor_hacienda_cr (pp. 22–23)."""

from odoo.tests import tagged
from odoo.tests.common import BaseCase

from odoo.addons.ae360_fe.cr_fe_services.validation._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
)
from odoo.addons.ae360_fe.cr_fe_services.validation.validacion_receptor_hacienda_cr import (
    aplicar_validacion_receptor_v44,
)
from odoo.addons.ae360_fe.cr_fe_services.validation.tests.helpers import (
    receptor_minimo,
    xml_desde_fragmento,
)


@tagged("post_install", "-at_install", "ae360_fe_validation")
class TestValidacionReceptorV44(BaseCase):
    def test_fe_sin_receptor_falla(self):
        raiz = xml_desde_fragmento("FacturaElectronica", "<CondicionVenta>01</CondicionVenta>")
        with self.assertRaises(ErrorValidacionReglasHacienda):
            aplicar_validacion_receptor_v44(raiz)

    def test_te_sin_receptor_ok(self):
        raiz = xml_desde_fragmento("TiqueteElectronico", "")
        aplicar_validacion_receptor_v44(raiz)

    def test_te_receptor_tipo_06_falla(self):
        cuerpo = receptor_minimo(tipo="06", numero="CF123")
        raiz = xml_desde_fragmento("TiqueteElectronico", cuerpo)
        with self.assertRaises(ErrorValidacionReglasHacienda):
            aplicar_validacion_receptor_v44(raiz)

    def test_fe_tipo_05_sin_condicion_12_falla(self):
        cuerpo = receptor_minimo(tipo="05", numero="PASSPORT123") + "<CondicionVenta>01</CondicionVenta>"
        raiz = xml_desde_fragmento("FacturaElectronica", cuerpo)
        with self.assertRaises(ErrorValidacionReglasHacienda):
            aplicar_validacion_receptor_v44(raiz)

    def test_fe_tipo_05_condicion_12_sin_referencia_falla(self):
        cuerpo = receptor_minimo(tipo="05", numero="PASSPORT123") + "<CondicionVenta>12</CondicionVenta>"
        raiz = xml_desde_fragmento("FacturaElectronica", cuerpo)
        with self.assertRaises(ErrorValidacionReglasHacienda):
            aplicar_validacion_receptor_v44(raiz)

    def test_fe_tipo_05_condicion_12_con_referencia_ok(self):
        cuerpo = (
            receptor_minimo(tipo="05", numero="PASSPORT123")
            + "<CondicionVenta>12</CondicionVenta>"
            + "<InformacionReferencia><TipoDocIR>01</TipoDocIR>"
            "<Numero>50601010100010123456789</Numero>"
            "<FechaEmisionIR>2024-01-15T10:00:00-06:00</FechaEmisionIR></InformacionReferencia>"
        )
        raiz = xml_desde_fragmento("FacturaElectronica", cuerpo)
        aplicar_validacion_receptor_v44(raiz)

    def test_fe_receptor_happy_path(self):
        raiz = xml_desde_fragmento("FacturaElectronica", receptor_minimo())
        aplicar_validacion_receptor_v44(raiz)
