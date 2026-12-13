# -*- coding: utf-8 -*-

from odoo import fields, models

from ..utils.impresora_red import (
    ConstructorZpl,
    _es_ean13_valido,
    _sanear_zpl,
)


SIMBOLOGIAS = [
    ("none", "Sin código de barras"),
    ("code128", "Code 128"),
    ("ean13", "EAN-13"),
    ("qr", "QR"),
]

DATO_ORIGEN = [
    ("default_code", "Referencia interna (default_code)"),
    ("barcode", "Código de barras (barcode)"),
    ("auto", "Automático (EAN-13 si es válido, si no referencia)"),
]

DPIS = [("203", "203 dpi (8 dots/mm)"), ("300", "300 dpi (12 dots/mm)")]


class ResCompany(models.Model):
    _inherit = "res.company"

    ae360_nombre_comercial_ticket = fields.Char(
        string="Nombre de fantasía (ticket y etiquetas)",
        help="Nombre comercial o de fantasía (p. ej. Los Paticas). En Odoo el «Nombre de la compañía» "
        "del contacto suele ser la razón social fiscal; use este campo para el titular grande del ticket "
        "y de la etiqueta ZPL. Si queda vacío se usará el nombre de la compañía.",
    )
    ae360_ticket_texto_legal = fields.Text(
        string="Texto legal del ticket",
        help="Pie del ticket (PDF y térmico). Respete Enter para nuevas líneas (CRLF). "
        "Use **así** para resaltar en negrita el fragmento entre asteriscos dobles.",
    )
    ae360_ticket_razon_social = fields.Char(
        string="Razón social en ticket (opcional)",
        help="Texto fijo bajo el nombre de fantasía (una o varias líneas). "
        "Si queda vacío, en el ticket se mostrarán el nombre de la compañía (razón social) y el Tax ID / NIT "
        "definidos en la ficha de la compañía.",
    )
    ae360_ticket_ancho_papel = fields.Selection(
        selection=[
            ("80", "80 mm (típico ~48 columnas)"),
            ("58", "58 mm (típico ~32 columnas)"),
        ],
        string="Ancho papel ticket térmico / PDF",
        default="80",
        help="Define el ancho lógico en caracteres monoespaciados para ESC/POS y el ancho visual del PDF.",
    )

    ae360_etiqueta_simbologia = fields.Selection(
        selection=SIMBOLOGIAS,
        string="Simbología etiqueta",
        default="code128",
    )
    ae360_etiqueta_dato_origen = fields.Selection(
        selection=DATO_ORIGEN,
        string="Dato del barcode",
        default="default_code",
    )
    ae360_etiqueta_ancho_mm = fields.Float(
        string="Ancho etiqueta (mm)",
        default=50.0,
    )
    ae360_etiqueta_alto_mm = fields.Float(
        string="Alto etiqueta (mm)",
        default=30.0,
    )
    ae360_etiqueta_dpi = fields.Selection(
        selection=DPIS,
        string="Resolución impresora",
        default="203",
    )
    ae360_etiqueta_alto_barcode_dots = fields.Integer(
        string="Alto barcode (dots)",
        default=60,
    )

    ae360_print_ws_port = fields.Integer(
        string="Puerto WebSocket por defecto",
        default=8765,
        help="Puerto que usará el cliente de impresión para escuchar peticiones.",
    )
    ae360_print_polling_interval = fields.Integer(
        string="Intervalo de polling (segundos)",
        default=30,
        help="Cada cuántos segundos el cliente consulta trabajos pendientes.",
    )
    ae360_print_auto_register = fields.Boolean(
        string="Auto-registrar clientes",
        default=True,
        help="Si está marcado, los clientes nuevos se registran automáticamente sin validación manual.",
    )
    ae360_print_job_retention_days = fields.Integer(
        string="Retención de trabajos (días)",
        default=30,
        help="Días que se conservan los trabajos completados antes de eliminarlos.",
    )

    def _ae360_dato_para_barcode(self, producto):
        """Devuelve el dato a codificar según la configuración."""
        self.ensure_one()
        default_code = (producto.default_code or "").strip()
        codigo_barras = (producto.barcode or "").strip()
        modo = self.ae360_etiqueta_dato_origen or "default_code"
        if modo == "default_code":
            return default_code or codigo_barras
        if modo == "barcode":
            return codigo_barras or default_code
        if modo == "auto":
            if _es_ean13_valido(codigo_barras):
                return codigo_barras
            return default_code or codigo_barras
        return default_code or codigo_barras

    def _ae360_dimensiones_etiqueta_dots(self):
        self.ensure_one()
        dpi = int(self.ae360_etiqueta_dpi or "203")
        ancho_mm = self.ae360_etiqueta_ancho_mm or 50.0
        alto_mm = self.ae360_etiqueta_alto_mm or 30.0
        ancho_dots = int(round(ancho_mm * dpi / 25.4))
        alto_dots = int(round(alto_mm * dpi / 25.4))
        return ancho_dots, alto_dots

    def _ae360_construir_zpl_colilla(self, producto):
        """Construye la colilla ZPL para ``producto`` (product.template o product.product)."""
        self.ensure_one()

        ancho_dots, alto_dots = self._ae360_dimensiones_etiqueta_dots()
        constructor = ConstructorZpl(ancho_dots=ancho_dots, alto_dots=alto_dots)

        nombre_comercial = _sanear_zpl(self.ae360_nombre_comercial_ticket or self.name)
        nombre_producto = _sanear_zpl(producto.display_name or producto.name)
        descripcion_extra = _sanear_zpl(getattr(producto, "description_sale", "") or "")
        referencia = _sanear_zpl(producto.default_code or "")

        margen_x = max(8, int(ancho_dots * 0.03))
        offset_encabezado = max(margen_x, int(ancho_dots * 0.18))

        escala = alto_dots / 240.0
        padding = max(4, int(alto_dots * 0.02))
        y_cursor = max(8, int(alto_dots * 0.04))

        alto_encabezado = max(18, int(32 * escala))
        constructor.texto(offset_encabezado, y_cursor, nombre_comercial, fuente="0", alto=alto_encabezado)
        y_cursor += alto_encabezado + padding

        if referencia:
            alto_ref = max(14, int(28 * escala))
            constructor.texto(margen_x, y_cursor, referencia, fuente="0", alto=alto_ref)
            y_cursor += alto_ref + padding

        if nombre_producto:
            alto_nom = max(12, int(22 * escala))
            constructor.texto(margen_x, y_cursor, nombre_producto[:48], fuente="0", alto=alto_nom)
            y_cursor += alto_nom + padding

        if descripcion_extra:
            alto_desc = max(10, int(20 * escala))
            constructor.texto(margen_x, y_cursor, descripcion_extra[:48], fuente="0", alto=alto_desc)
            y_cursor += alto_desc + padding

        dato = self._ae360_dato_para_barcode(producto)
        if dato:
            alto_barcode = max(20, int(self.ae360_etiqueta_alto_barcode_dots or 60))
            y_barcode = max(y_cursor, alto_dots - alto_barcode - 32)
            constructor.barcode(
                x=margen_x,
                y=y_barcode,
                simbologia=self.ae360_etiqueta_simbologia or "code128",
                dato=dato,
                alto=alto_barcode,
                ancho_modulo=2,
                ratio=3,
                mostrar_texto=True,
            )

        return constructor.cadena_resultado

    def _ae360_caracteres_ticket_termico(self):
        """Columnas lógicas para ticket según ancho de papel configurado."""
        self.ensure_one()
        if (self.ae360_ticket_ancho_papel or "80") == "58":
            return 32
        return 48

    def _ae360_ancho_papel_ticket_mm(self):
        self.ensure_one()
        return 58 if (self.ae360_ticket_ancho_papel or "80") == "58" else 80
