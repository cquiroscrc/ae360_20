# -*- coding: utf-8 -*-

from odoo.tests import TransactionCase

from odoo.addons.ae360_print.utils.impresora_red import (
    ConstructorEscpos,
    ConstructorZpl,
    _checksum_ean13,
    _es_ean13_valido,
    _sanear_zpl,
)


class TestChecksumEAN13(TransactionCase):
    def test_checksum_known_value(self):
        self.assertEqual(_checksum_ean13("590123412345"), "7")

    def test_ean13_valid(self):
        self.assertTrue(_es_ean13_valido("5901234123457"))

    def test_ean13_invalid_checksum(self):
        self.assertFalse(_es_ean13_valido("5901234123458"))

    def test_ean13_empty(self):
        self.assertFalse(_es_ean13_valido(""))

    def test_ean13_non_numeric(self):
        self.assertFalse(_es_ean13_valido("abc"))

    def test_ean13_short(self):
        self.assertFalse(_es_ean13_valido("12345"))


class TestSanearZpl(TransactionCase):
    def test_caret_removed(self):
        self.assertEqual(_sanear_zpl("hello^world"), "hello world")

    def test_tilde_removed(self):
        self.assertEqual(_sanear_zpl("test~cmd"), "test cmd")

    def test_stripped(self):
        self.assertEqual(_sanear_zpl("  ok  "), "ok")

    def test_none(self):
        self.assertEqual(_sanear_zpl(None), "")

    def test_empty(self):
        self.assertEqual(_sanear_zpl(""), "")


class TestConstructorEscpos(TransactionCase):
    def test_init_produces_bytes(self):
        c = ConstructorEscpos()
        result = c.bytes_resultado
        self.assertIsInstance(result, bytes)
        self.assertTrue(len(result) > 0)

    def test_linea_contains_text(self):
        c = ConstructorEscpos()
        c.linea("Hello")
        self.assertIn(b"Hello", c.bytes_resultado)

    def test_corte_total(self):
        c = ConstructorEscpos()
        c.cortar(tipo="total")
        self.assertIn(b"\x1d\x56\x00", c.bytes_resultado)

    def test_corte_parcial(self):
        c = ConstructorEscpos()
        c.cortar(tipo="parcial")
        self.assertIn(b"\x1d\x56\x01", c.bytes_resultado)

    def test_barcode_code128(self):
        c = ConstructorEscpos()
        c.barcode("1234567890", simbologia="code128")
        result = c.bytes_resultado
        self.assertIsInstance(result, bytes)
        self.assertIn(b"\x1d\x6b", result)
        self.assertIn(b"1234567890", result)

    def test_barcode_ean13(self):
        c = ConstructorEscpos()
        c.barcode("5901234123457", simbologia="ean13")
        result = c.bytes_resultado
        self.assertIn(b"\x1d\x6b", result)

    def test_barcode_empty_ignored(self):
        c = ConstructorEscpos()
        before = len(c.bytes_resultado)
        c.barcode("", simbologia="code128")
        self.assertEqual(len(c.bytes_resultado), before)


class TestConstructorZpl(TransactionCase):
    def test_basic_structure(self):
        c = ConstructorZpl(ancho_dots=400, alto_dots=240)
        result = c.cadena_resultado
        self.assertTrue(result.startswith("^XA"))
        self.assertTrue(result.endswith("^XZ"))
        self.assertIn("^PW400", result)
        self.assertIn("^LL240", result)

    def test_texto(self):
        c = ConstructorZpl()
        c.texto(10, 20, "Hello")
        result = c.cadena_resultado
        self.assertIn("Hello", result)
        self.assertIn("^FO10,20", result)

    def test_texto_empty_ignored(self):
        c = ConstructorZpl()
        before = c.cadena_resultado
        c.texto(10, 20, "")
        self.assertEqual(c.cadena_resultado, before)

    def test_barcode_code128(self):
        c = ConstructorZpl()
        symbology = c.barcode(10, 100, "code128", "ABC123", alto=60)
        self.assertEqual(symbology, "code128")
        self.assertIn("^BCN", c.cadena_resultado)

    def test_barcode_ean13_valid(self):
        c = ConstructorZpl()
        symbology = c.barcode(10, 100, "ean13", "5901234123457", alto=60)
        self.assertEqual(symbology, "ean13")
        self.assertIn("^BEN", c.cadena_resultado)

    def test_barcode_ean13_fallback(self):
        c = ConstructorZpl()
        symbology = c.barcode(10, 100, "ean13", "NOT-EAN", alto=60)
        self.assertEqual(symbology, "code128")

    def test_barcode_qr(self):
        c = ConstructorZpl()
        symbology = c.barcode(10, 100, "qr", "https://example.com", alto=60)
        self.assertEqual(symbology, "qr")
        self.assertIn("^BQN", c.cadena_resultado)

    def test_barcode_none_returns_none(self):
        c = ConstructorZpl()
        symbology = c.barcode(10, 100, "none", "ABC", alto=60)
        self.assertEqual(symbology, "none")
