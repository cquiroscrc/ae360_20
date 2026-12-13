# -*- coding: utf-8 -*-
"""Pruebas de compatibilidad de PIN para apertura PKCS#12."""

from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "ae360_fe_validation")
class TestCertificadoPinPkcs12(TransactionCase):
    def test_pin_14_caracteres_genera_candidatos(self):
        company_model = self.env["res.company"]
        pin = "12345678901234"
        candidatos = company_model._l10n_cr_fe_pin_pkcs12_candidatos(pin)
        self.assertTrue(candidatos)
        self.assertEqual(candidatos[0], pin.encode("utf-8"))
        # UTF-16 se eliminó: provoca PanicException en cryptography/OpenSSL modernos.
        self.assertNotIn(pin.encode("utf-16-be"), candidatos)

    def test_pin_muy_corto_falla(self):
        company_model = self.env["res.company"]
        with self.assertRaises(ValueError):
            company_model._l10n_cr_fe_pin_pkcs12_candidatos("123")
