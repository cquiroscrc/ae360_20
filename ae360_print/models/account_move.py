# -*- coding: utf-8 -*-

import re
import unicodedata
from html import escape as html_escape

from markupsafe import Markup

from odoo import _, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_date, format_datetime
from odoo.tools.misc import formatLang

from ..utils.impresora_red import ConstructorEscpos

ANCHO_TICKET_CARACTERES = 48  # Reserva si no hay compañía


class AccountMove(models.Model):
    _inherit = "account.move"

    ae360_ultima_impresion_ticket = fields.Datetime(
        string="Última impresión ticket térmico",
        copy=False,
        groups="account.group_account_invoice",
    )

    def _ae360_nombre_cliente_comprobante(self):
        """Nombre mostrado en impresión, sin alterar la ficha del cliente."""
        self.ensure_one()
        nombre_manual = ""
        if "ae360_partner_display_name" in self._fields:
            nombre_manual = (self.ae360_partner_display_name or "").strip()
        return nombre_manual or (self.partner_id.name or "").strip()

    def _ae360_lineas_producto_ticket(self):
        self.ensure_one()
        return self.invoice_line_ids.filtered(
            lambda linea: linea.display_type in ("product", False)
        )

    def _ae360_escpos_anchos_columnas_linea(self, ancho):
        """Anchos fijos Cant / Desc / P.U. / Total según ancho de ticket."""
        ancho = int(ancho or ANCHO_TICKET_CARACTERES)
        if ancho >= 42:
            w_cant, w_pu, w_tot = 6, 12, 14
        elif ancho >= 36:
            w_cant, w_pu, w_tot = 5, 10, 12
        else:
            w_cant, w_pu, w_tot = 5, 8, 10
        w_desc = max(6, ancho - w_cant - w_pu - w_tot - 3)
        return w_cant, w_pu, w_tot, w_desc

    def _ae360_descripcion_linea_ticket(self, linea):
        """Nombre del producto; evita usar solo el código interno como descripción."""
        producto = linea.product_id
        texto_nombre = (linea.name or "").replace("\n", " ").strip()
        if producto:
            nombre_producto = (producto.name or producto.display_name or "").replace("\n", " ").strip()
            codigo = (producto.default_code or "").strip()
            if texto_nombre and texto_nombre not in (nombre_producto, codigo, ""):
                if codigo and texto_nombre.replace(" ", "") == codigo.replace(" ", ""):
                    return nombre_producto
                return f"{nombre_producto} — {texto_nombre}".strip(" —")
            return nombre_producto or texto_nombre or "—"
        return texto_nombre or "—"

    def _ae360_fusionar_trozos_misma_negrita(self, tokens):
        fusion = []
        for tok in tokens:
            if fusion and fusion[-1]["negrita"] == tok["negrita"]:
                fusion[-1]["texto"] += tok["texto"]
            else:
                fusion.append({"negrita": tok["negrita"], "texto": tok["texto"]})
        return fusion

    def _ae360_partir_linea_legal_en_fisicas(self, fragmentos, ancho):
        """Parte una línea lógica con negrita alterna en líneas físicas <= ancho."""
        fragmentos = fragmentos or []
        texto_unido = "".join((f.get("texto") or "") for f in fragmentos)
        if len(texto_unido) <= ancho:
            return [fragmentos]
        tokens = []
        for frag in fragmentos:
            fragmento_texto = frag.get("texto") or ""
            negrita = bool(frag.get("negrita"))
            for trozo in re.findall(r"\S+|\s+", fragmento_texto):
                tokens.append({"negrita": negrita, "texto": trozo})
        if not tokens:
            return [fragmentos]
        lineas = []
        actual = []
        ocupado = 0
        for tok in tokens:
            lt = len(tok["texto"])
            if lt > ancho:
                if actual:
                    lineas.append(self._ae360_fusionar_trozos_misma_negrita(actual))
                    actual = []
                    ocupado = 0
                fragmento_largo = tok["texto"]
                for i in range(0, lt, ancho):
                    lineas.append(
                        [{"negrita": tok["negrita"], "texto": fragmento_largo[i : i + ancho]}]
                    )
                continue
            if ocupado + lt > ancho and actual:
                lineas.append(self._ae360_fusionar_trozos_misma_negrita(actual))
                actual = []
                ocupado = 0
            actual.append(tok)
            ocupado += lt
        if actual:
            lineas.append(self._ae360_fusionar_trozos_misma_negrita(actual))
        return lineas if lineas else [fragmentos]

    def _ae360_texto_hora_ticket(self):
        """Hora mostrada: envío FE si existe; si no, hora de creación del asiento (local usuario)."""
        self.ensure_one()
        zona = self.env.user.tz or "America/Costa_Rica"
        if "l10n_cr_fe_fecha_envio" in self._fields and self.l10n_cr_fe_fecha_envio:
            return format_datetime(
                self.env,
                self.l10n_cr_fe_fecha_envio,
                tz=zona,
                dt_format="HH:mm:ss",
            )
        return format_datetime(
            self.env,
            self.create_date,
            tz=zona,
            dt_format="HH:mm:ss",
        )

    def _ae360_numero_factura_para_ticket(self):
        """Número mostrado en cabecera y QR provisional (name, referencias o id)."""
        self.ensure_one()
        numero = (self.name or "").strip()
        if not numero or numero == "/":
            numero = (self.payment_reference or self.ref or "").strip()
        if not numero:
            numero = _("Borrador") if self.state == "draft" else str(self.id)
        return numero

    def _ae360_texto_qr_para_ticket(self):
        """Contenido del QR: texto oficial Hacienda (~20) si existe; si no, número de factura.

        Cuando ``ae360_fe`` defina ``l10n_cr_fe_texto_qr`` (u otro campo listado), se usará
        automáticamente. Mientras tanto el QR lleva el número de factura Odoo.
        """
        self.ensure_one()
        nombres_campo_dato_oficial = (
            "l10n_cr_fe_texto_qr",
            "l10n_cr_fe_datos_qr",
        )
        for nombre_campo in nombres_campo_dato_oficial:
            if nombre_campo not in self._fields:
                continue
            texto_oficial = (getattr(self, nombre_campo, None) or "").strip()
            if texto_oficial:
                return texto_oficial
        if "l10n_cr_fe_consecutivo" in self._fields:
            consecutivo_fe = (self.l10n_cr_fe_consecutivo or "").strip()
            if len(consecutivo_fe) == 20:
                return consecutivo_fe
        return self._ae360_numero_factura_para_ticket()

    def _ae360_datos_fe_ticket(self):
        """Clave, consecutivo y QR para facturas; siempre devuelve dict en facturas para mostrar títulos."""
        self.ensure_one()
        if not self.is_invoice(include_receipts=True):
            return None
        from urllib.parse import quote_plus

        clave = ""
        consecutivo = ""
        if "l10n_cr_fe_clave" in self._fields:
            clave = (self.l10n_cr_fe_clave or "").strip()
        if "l10n_cr_fe_consecutivo" in self._fields:
            consecutivo = (self.l10n_cr_fe_consecutivo or "").strip()
        if not clave:
            clave = self._ae360_extraer_clave_numerica_desde_texto()
        qr_valor = self._ae360_texto_qr_para_ticket()
        qr_src = ""
        if qr_valor:
            qr_src = (
                "/report/barcode/?barcode_type=QR&value=%s&width=200&height=200&barLevel=M"
                % quote_plus(qr_valor)
            )
        return {
            "clave": clave,
            "consecutivo": consecutivo,
            "qr_valor": qr_valor,
            "qr_src": qr_src,
        }

    def _ae360_extraer_clave_numerica_desde_texto(self):
        """Busca 50 dígitos seguidos (clave típica FE CR) en ref u otros campos."""
        self.ensure_one()
        patron = re.compile(r"\d{50}")
        nombres = ("ref", "payment_reference", "name", "invoice_origin")
        for nombre in nombres:
            if nombre not in self._fields:
                continue
            texto = getattr(self, nombre, None) or ""
            if not isinstance(texto, str) or not texto:
                continue
            compacto = re.sub(r"\s+", "", texto)
            hallado = patron.search(compacto)
            if hallado:
                return hallado.group(0)
        return ""

    def _ae360_formato_importe_ticket(self, monto):
        """Importe para ticket: solo número formateado (sin símbolo de moneda)."""
        self.ensure_one()
        moneda = self.currency_id
        return formatLang(
            self.env,
            monto,
            grouping=True,
            digits=moneda.decimal_places,
            currency_obj=None,
        )

    def _ae360_datos_ticket_layout(self):
        """Estructura única para PDF QWeb y ticket ESC/POS (textos ya formateados)."""
        self.ensure_one()
        compania = self.company_id
        moneda = self.currency_id
        partner = self.partner_id

        nombre_comercial = (
            compania.ae360_nombre_comercial_ticket or compania.name or ""
        ).strip()
        nombre_legal_compania = (compania.name or "").strip()
        tax_id_compania = (compania.vat or compania.company_registry or "").strip()
        razon_manual = (compania.ae360_ticket_razon_social or "").strip()
        if razon_manual:
            texto_bajo_fantasia = razon_manual
            razon_es_manual = True
        else:
            texto_bajo_fantasia = " ".join(
                parte for parte in (nombre_legal_compania, tax_id_compania) if parte
            ).strip()
            razon_es_manual = False

        fecha_txt = format_date(
            self.env, self.invoice_date or fields.Date.context_today(self)
        )
        hora_txt = self._ae360_texto_hora_ticket()
        numero = self._ae360_numero_factura_para_ticket()

        termino = ""
        if self.invoice_payment_term_id:
            termino = self.invoice_payment_term_id.display_name
        linea_medio = self.preferred_payment_method_line_id
        if not linea_medio:
            if self.is_sale_document(include_receipts=True):
                linea_medio = partner.property_inbound_payment_method_line_id
            elif self.is_purchase_document():
                linea_medio = partner.property_outbound_payment_method_line_id
        medio_pago = (linea_medio.display_name if linea_medio else "").strip()
        vendedor = ""
        if self.invoice_user_id:
            vendedor = self.invoice_user_id.display_name
        correo = (partner.email or "").strip()
        ref_cliente = (getattr(partner, "ref", None) or "").strip()

        lineas_producto = self._ae360_lineas_producto_ticket()
        lineas = []
        total_bruto_lista = 0.0
        for linea in lineas_producto:
            qty = linea.quantity or 0.0
            pu = linea.price_unit or 0.0
            total_bruto_lista += qty * pu
            descripcion = self._ae360_descripcion_linea_ticket(linea)
            ref_producto = (linea.product_id.default_code or "").strip()
            lineas.append(
                {
                    "cantidad": f"{qty:.2f}",
                    "descripcion": descripcion,
                    "referencia": ref_producto,
                    "precio_unitario": self._ae360_formato_importe_ticket(pu),
                    "subtotal": self._ae360_formato_importe_ticket(linea.price_subtotal),
                }
            )

        suma_subtotales = sum(linea.price_subtotal for linea in lineas_producto)
        descuento_val = max(0.0, total_bruto_lista - suma_subtotales)
        exoneracion = 0.0

        totales = {
            "subtotal": self._ae360_formato_importe_ticket(self.amount_untaxed),
            "descuento": self._ae360_formato_importe_ticket(descuento_val),
            "impuesto": self._ae360_formato_importe_ticket(self.amount_tax),
            "exoneracion": self._ae360_formato_importe_ticket(exoneracion),
            "total": self._ae360_formato_importe_ticket(self.amount_total),
        }

        texto_legal_fuente = compania.ae360_ticket_texto_legal or ""
        hay_texto_legal = bool(texto_legal_fuente.strip())
        texto_legal_lineas = (
            self._ae360_parsear_texto_markdown_basico(texto_legal_fuente)
            if hay_texto_legal
            else []
        )
        if hay_texto_legal:
            lineas_html = []
            for linea_fr in texto_legal_lineas:
                trozos = []
                for frag in linea_fr:
                    tx = html_escape(frag.get("texto") or "")
                    if frag.get("negrita"):
                        trozos.append(
                            '<b style="font-weight:700;font-size:inherit;">%s</b>' % tx
                        )
                    else:
                        trozos.append(tx)
                lineas_html.append("".join(trozos))
            texto_legal_html = Markup("<br/>".join(lineas_html))
        else:
            texto_legal_html = Markup("")
        es_reimpresion = bool(self.ae360_ultima_impresion_ticket)
        tipo_ejemplar = _("REIMPRESIÓN") if es_reimpresion else _("ORIGINAL")
        ancho_caracteres = compania._ae360_caracteres_ticket_termico()
        ancho_papel_mm = compania._ae360_ancho_papel_ticket_mm()
        es_ticket_estrecho = ancho_caracteres <= 36

        return {
            "ancho_caracteres": ancho_caracteres,
            "ancho_papel_mm": ancho_papel_mm,
            "es_ticket_estrecho": es_ticket_estrecho,
            "cabecera": {
                "nombre_comercial": nombre_comercial,
                "linea_empresa": texto_bajo_fantasia,
                "razon_es_manual": razon_es_manual,
                "nombre_legal": nombre_legal_compania,
                "tax_id": tax_id_compania,
                "numero_documento": numero,
                "fecha": fecha_txt,
                "hora": hora_txt,
                "tipo_ejemplar": tipo_ejemplar,
            },
            "cliente": {
                "nombre": self._ae360_nombre_cliente_comprobante(),
                "vat": (partner.vat or "").strip(),
                "email": correo,
                "termino_pago": termino,
                "medio_pago": medio_pago,
                "vendedor": vendedor,
                "referencia": ref_cliente,
            },
            "lineas": lineas,
            "totales": totales,
            "fe": self._ae360_datos_fe_ticket(),
            "texto_legal": texto_legal_fuente,
            "texto_legal_lineas": texto_legal_lineas,
            "texto_legal_html": texto_legal_html,
            "pie": _("Muchas gracias por su compra"),
        }

    def _ae360_escpos_separador(self, constructor, ancho=None, caracter="-"):
        ancho = ancho or ANCHO_TICKET_CARACTERES
        constructor.linea(caracter * max(1, int(ancho)))

    def _ae360_escpos_linea_etiqueta_valor(
        self, constructor, etiqueta, valor, ancho=None, siempre_etiqueta=False
    ):
        ancho = ancho or ANCHO_TICKET_CARACTERES
        etiqueta = (etiqueta or "").strip()
        valor_txt = (valor or "").strip()
        if not siempre_etiqueta and not valor_txt:
            return
        mostrar = valor_txt if valor_txt else "—"
        texto = f"{etiqueta}: {mostrar}"
        if len(texto) <= ancho:
            constructor.linea(texto)
            return
        constructor.linea(f"{etiqueta}:")
        for parte in self._ae360_partir_texto_escpos(mostrar, ancho):
            constructor.linea(parte)

    def _ae360_partir_texto_escpos(self, texto, ancho):
        texto = (texto or "").strip()
        if not texto:
            return []
        palabras = texto.split()
        lineas = []
        actual = ""
        for palabra in palabras:
            candidato = (actual + " " + palabra).strip() if actual else palabra
            if len(candidato) <= ancho:
                actual = candidato
            else:
                if actual:
                    lineas.append(actual)
                if len(palabra) > ancho:
                    for i in range(0, len(palabra), ancho):
                        lineas.append(palabra[i : i + ancho])
                    actual = ""
                else:
                    actual = palabra
        if actual:
            lineas.append(actual)
        return lineas

    def _ae360_parsear_texto_markdown_basico(self, texto):
        """Respetar saltos de línea (CRLF) y marcas **negrita** (fragmentos alternos)."""
        contenido = texto or ""
        contenido = unicodedata.normalize("NFKC", contenido)
        contenido = (
            contenido.replace("\u204e", "*")
            .replace("\ufe61", "*")
            .replace("\uff0a", "*")
        )
        contenido = contenido.replace("\r\n", "\n").replace("\r", "\n")
        resultado = []
        for linea in contenido.split("\n"):
            partes = linea.split("**")
            fragmentos = []
            for indice, parte in enumerate(partes):
                fragmentos.append({"negrita": indice % 2 == 1, "texto": parte})
            resultado.append(fragmentos)
        return resultado

    def _ae360_escpos_imprimir_linea_legal_fragmentos(self, constructor, fragmentos, ancho):
        """Imprime una línea lógica del texto legal (negrita vía ESC E, compatible con más térmicas)."""
        ancho = ancho or ANCHO_TICKET_CARACTERES
        fragmentos = fragmentos or []
        if len(fragmentos) == 1 and not (fragmentos[0].get("texto") or "").strip():
            constructor.establecer_modo()
            constructor.enfasis(False)
            constructor.salto()
            return
        for linea_fr in self._ae360_partir_linea_legal_en_fisicas(fragmentos, ancho):
            constructor.establecer_modo()
            for frag in linea_fr:
                constructor.enfasis(bool(frag.get("negrita")))
                constructor.texto(frag.get("texto") or "")
            constructor.enfasis(False)
            constructor.salto()

    def _ae360_escpos_linea_etiqueta_importe_derecha(self, constructor, etiqueta, valor_txt, ancho):
        """Fila SUBTOTAL: importe con la etiqueta (y dos puntos) hacia la derecha antes del número."""
        ancho = int(ancho or ANCHO_TICKET_CARACTERES)
        etiqueta_con_dos = f"{etiqueta}:"
        v = str(valor_txt or "").strip()
        if len(v) > ancho - 1:
            v = v[: max(1, ancho - 1)]
        hueco = max(1, ancho - len(v) - 1)
        etiqueta_visible = etiqueta_con_dos
        if len(etiqueta_con_dos) > hueco:
            etiqueta_visible = etiqueta_con_dos[-hueco:]
        parte_izq = etiqueta_visible.rjust(hueco)
        linea = (parte_izq + " " + v)[:ancho]
        constructor.alinear("left")
        constructor.linea(linea)

    def _ae360_escpos_fila_linea_producto(self, constructor, fila, ancho=None):
        """Cantidad | descripción truncada | P.U | total (ancho fijo)."""
        ancho = ancho or ANCHO_TICKET_CARACTERES
        w_cant, w_pu, w_tot, w_desc = self._ae360_escpos_anchos_columnas_linea(ancho)
        cant = (fila.get("cantidad") or "")[:w_cant].rjust(w_cant)
        pu = (fila.get("precio_unitario") or "")[:w_pu].rjust(w_pu)
        tot = (fila.get("subtotal") or "")[:w_tot].rjust(w_tot)
        desc = (fila.get("descripcion") or "")[:w_desc].ljust(w_desc)
        constructor.linea(f"{cant} {desc} {pu} {tot}")
        ref = (fila.get("referencia") or "").strip()
        if ref:
            constructor.linea(f"  {ref[: ancho - 2]}")

    def _ae360_construir_ticket_escpos(self):
        """Ticket térmico ESC/POS usando la misma estructura que el informe QWeb."""
        self.ensure_one()
        layout = self._ae360_datos_ticket_layout()
        ancho = layout["ancho_caracteres"]
        c = ConstructorEscpos()

        c.alinear("center")
        c.enfasis(True)
        c.linea(layout["cabecera"]["tipo_ejemplar"])
        c.enfasis(False)
        c.salto()
        c.establecer_modo(doble_alto=True, doble_ancho=True, enfasis=True)
        c.linea(layout["cabecera"]["nombre_comercial"])
        c.establecer_modo()
        c.salto()
        cab = layout["cabecera"]
        if cab.get("razon_es_manual"):
            texto_razon = (cab.get("linea_empresa") or "").strip()
            if texto_razon:
                for parte in self._ae360_partir_texto_escpos(texto_razon, ancho):
                    c.linea(parte)
            else:
                c.linea("—")
        else:
            nombre_legal = (cab.get("nombre_legal") or "").strip()
            tax_id = (cab.get("tax_id") or "").strip()
            if nombre_legal:
                for parte in self._ae360_partir_texto_escpos(nombre_legal, ancho):
                    c.linea(parte)
            if tax_id:
                c.linea(_("NIT: %s") % tax_id)
            if not nombre_legal and not tax_id:
                c.linea("—")
        c.salto()
        c.establecer_modo(doble_alto=True, doble_ancho=True, enfasis=True)
        c.linea(layout["cabecera"]["numero_documento"])
        c.establecer_modo()
        c.linea(_("Fecha: %s") % layout["cabecera"]["fecha"])
        c.linea(_("Hora: %s") % layout["cabecera"]["hora"])
        c.salto()

        c.alinear("left")
        self._ae360_escpos_separador(c, ancho, "=")
        cli = layout["cliente"]
        self._ae360_escpos_linea_etiqueta_valor(
            c, _("Nombre"), cli["nombre"], ancho, siempre_etiqueta=True
        )
        self._ae360_escpos_linea_etiqueta_valor(
            c, "NIT", cli["vat"], ancho, siempre_etiqueta=True
        )
        self._ae360_escpos_linea_etiqueta_valor(
            c, _("Correo"), cli["email"], ancho, siempre_etiqueta=True
        )
        self._ae360_escpos_linea_etiqueta_valor(
            c, _("Medio de pago"), cli["medio_pago"], ancho, siempre_etiqueta=True
        )
        self._ae360_escpos_linea_etiqueta_valor(
            c, _("Plazo"), cli["termino_pago"], ancho, siempre_etiqueta=True
        )
        self._ae360_escpos_linea_etiqueta_valor(
            c, _("Cliente"), cli["referencia"], ancho, siempre_etiqueta=True
        )
        self._ae360_escpos_linea_etiqueta_valor(
            c, _("Vendedor"), cli["vendedor"], ancho, siempre_etiqueta=True
        )
        c.salto()
        self._ae360_escpos_separador(c, ancho, "=")
        c.enfasis(True)
        w_cant, w_pu, w_tot, w_desc = self._ae360_escpos_anchos_columnas_linea(ancho)
        etiqueta_descripcion = _("Desc.") if w_desc < 12 else _("Descripción")
        cab = (
            _("Cant")[:w_cant].ljust(w_cant)
            + " "
            + etiqueta_descripcion[:w_desc].ljust(w_desc)
            + " "
            + _("P.U.")[:w_pu].rjust(w_pu)
            + " "
            + _("Total")[:w_tot].rjust(w_tot)
        )
        c.linea(cab[:ancho])
        c.enfasis(False)
        self._ae360_escpos_separador(c, ancho, "=")
        for fila in layout["lineas"]:
            self._ae360_escpos_fila_linea_producto(c, fila, ancho)
        c.salto()
        self._ae360_escpos_separador(c, ancho, "=")

        tot = layout["totales"]
        self._ae360_escpos_linea_etiqueta_importe_derecha(
            c, _("SUBTOTAL"), tot["subtotal"], ancho
        )
        self._ae360_escpos_linea_etiqueta_importe_derecha(
            c, _("DESCUENTO"), tot["descuento"], ancho
        )
        self._ae360_escpos_linea_etiqueta_importe_derecha(
            c, _("IMPUESTO"), tot["impuesto"], ancho
        )
        self._ae360_escpos_linea_etiqueta_importe_derecha(
            c, _("EXONERACIÓN"), tot["exoneracion"], ancho
        )
        c.salto()
        c.alinear("center")
        c.establecer_modo(doble_alto=True, doble_ancho=True, enfasis=True)
        c.linea("%s  %s" % (_("TOTAL"), tot["total"]))
        c.establecer_modo()
        c.enfasis(False)
        c.salto()

        c.alinear("left")
        self._ae360_escpos_separador(c, ancho, "=")
        c.enfasis(True)
        c.linea("%s:" % _("Texto legal"))
        c.enfasis(False)
        if layout.get("texto_legal_lineas"):
            for fragmentos_linea in layout["texto_legal_lineas"]:
                self._ae360_escpos_imprimir_linea_legal_fragmentos(
                    c, fragmentos_linea, ancho
                )
        else:
            c.linea("—")
        c.salto()

        c.alinear("center")
        c.linea(layout["pie"])
        c.salto()

        fe = layout.get("fe")
        if fe:
            c.alinear("left")
            self._ae360_escpos_separador(c, ancho, "=")
            c.enfasis(True)
            c.linea("%s:" % _("Factura electrónica"))
            c.enfasis(False)
            self._ae360_escpos_linea_etiqueta_valor(
                c, _("Consecutivo FE"), fe.get("consecutivo") or "", ancho, siempre_etiqueta=True
            )
            self._ae360_escpos_linea_etiqueta_valor(
                c, _("Clave"), fe.get("clave") or "", ancho, siempre_etiqueta=True
            )
            qr_valor = (fe.get("qr_valor") or "").strip()
            if qr_valor:
                c.salto()
                c.alinear("center")
                c.codigo_qr(qr_valor)
                c.salto()
            c.salto()

        c.salto(3)
        c.cortar()
        return c.bytes_resultado

    def action_ae360_imprimir_ticket_termico(self):
        """Abre el modal de impresión para tickets (ESC/POS)."""
        self.ensure_one()
        if self.move_type not in ("out_invoice", "out_refund", "in_invoice"):
            raise UserError(_("Este tipo de documento no está soportado para ticket térmico."))
        accion = self.env["ir.actions.act_window"]._for_xml_id(
            "ae360_print.action_ae360_impresion_wizard"
        )
        accion["context"] = {
            "default_proposito": "facturas",
            "default_move_id": self.id,
        }
        return accion
