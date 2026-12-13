# -*- coding: utf-8 -*-

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_datetime

from ..utils.impresora_red import probar_conexion
from ..models import drivers


class AE360ImpresionWizard(models.TransientModel):
    _name = "ae360.impresion.wizard"
    _description = "Asistente de impresión AE360"

    proposito = fields.Selection(
        [
            ("facturas", "Facturas / tickets"),
            ("etiquetas", "Etiquetas / colillas"),
        ],
        string="Propósito",
        required=True,
    )
    company_id = fields.Many2one(
        "res.company",
        string="Compañía",
        required=True,
        default=lambda self: self.env.company,
    )
    impresora_id = fields.Many2one(
        "ae360.impresora",
        string="Impresora",
        required=True,
    )
    estado_conexion = fields.Selection(
        [
            ("desconocido", "Sin probar"),
            ("probando", "Probando"),
            ("en_linea", "En línea"),
            ("sin_conexion", "Sin conexión"),
            ("error_contenido", "Error de contenido"),
        ],
        string="Estado",
        default="desconocido",
        readonly=True,
    )
    mensaje_resultado = fields.Text(string="Resultado", readonly=True)

    product_template_id = fields.Many2one("product.template", string="Producto", readonly=True)
    product_product_id = fields.Many2one("product.product", string="Variante", readonly=True)
    move_id = fields.Many2one("account.move", string="Documento", readonly=True)

    zpl_generado = fields.Text(string="ZPL generado", readonly=True)
    bytes_enviados = fields.Integer(string="Bytes enviados", readonly=True)

    def _get_context_key(self, proposito=None):
        proposito_val = proposito or self.proposito or self.env.context.get("default_proposito") or "general"
        return f"print:{proposito_val}"

    def _buscar_impresora_sugerida(self, company_id, user_id):
        dominio_base = [
            ("activa", "=", True),
            ("company_id", "=", company_id),
        ]
        impresora_usuario = self.env["ae360.impresora"].search(
            dominio_base + [("user_id", "=", user_id)],
            order="por_defecto DESC, orden_seleccion ASC, id ASC",
            limit=1,
        )
        if impresora_usuario:
            return impresora_usuario

        return self.env["ae360.impresora"].search(
            dominio_base + [("user_id", "=", False)],
            order="por_defecto DESC, orden_seleccion ASC, id ASC",
            limit=1,
        )

    @api.model
    def default_get(self, fields_list):
        valores = super().default_get(fields_list)
        proposito = valores.get("proposito") or self.env.context.get("default_proposito")
        if proposito:
            valores["proposito"] = proposito

        producto = self.env.context.get("default_product_template_id")
        variante = self.env.context.get("default_product_product_id")
        movimiento = self.env.context.get("default_move_id")
        if producto:
            valores["product_template_id"] = producto
        if variante:
            valores["product_product_id"] = variante
        if movimiento:
            valores["move_id"] = movimiento

        compania = self.env.company
        valores["company_id"] = compania.id
        proposito = valores.get("proposito")
        if proposito:
            context_key = self._get_context_key(proposito=proposito)
            impresora = self.env["ae360.print.default"].sudo().get_default_printer(
                compania.id,
                self.env.user.id,
                context_key,
            )
            if not impresora:
                impresora = self._buscar_impresora_sugerida(compania.id, self.env.user.id)
            valores["impresora_id"] = impresora.id if impresora else False
        return valores

    @api.onchange("proposito")
    def _onchange_proposito_impresora(self):
        compania = self.company_id or self.env.company
        if self.proposito:
            context_key = self._get_context_key()
            impresora = self.env["ae360.print.default"].sudo().get_default_printer(
                compania.id,
                self.env.user.id,
                context_key,
            )
            if not impresora:
                impresora = self._buscar_impresora_sugerida(compania.id, self.env.user.id)
            self.impresora_id = impresora

    def _action_refrescar_modal(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
            "name": _("Impresión"),
        }

    def _guardar_default_impresora(self):
        self.ensure_one()
        if not self.impresora_id:
            return
        context_key = self._get_context_key()
        self.env["ae360.print.default"].sudo().remember_selection(
            self.company_id.id,
            self.env.user.id,
            context_key,
            self.impresora_id.id,
        )

    def _obtener_accion_informe_qweb_pdf(self):
        """Acción de informe nativa de Odoo (``report_action``, contexto ``active_ids``)."""
        self.ensure_one()
        if self.proposito == "facturas":
            if not self.move_id:
                raise UserError(_("Este asistente no tiene un documento asociado."))
            factura = self.move_id
            if not factura.exists():
                raise UserError(
                    _(
                        "El documento ya no existe o fue eliminado. "
                        "Cierre el asistente y ábralo de nuevo desde la factura."
                    )
                )
            informe = self.env.ref("ae360_print.action_report_ticket_termico")
            return informe.report_action(factura, config=False)
        if self.proposito == "etiquetas":
            producto = self._obtener_producto_product_para_informe_etiqueta_pdf()
            if not producto.exists():
                raise UserError(
                    _(
                        "El producto ya no existe o fue eliminado. "
                        "Cierre el asistente y vuelva a abrirlo."
                    )
                )
            informe = self.env.ref("ae360_print.action_report_etiqueta_zpl")
            return informe.report_action(producto, config=False)
        raise UserError(_("No hay informe QWeb-PDF para este propósito."))

    def _generar_bytes_pdf_desde_informe(self):
        """Renderiza el informe con el motor estándar de Odoo (plantilla QWeb → PDF)."""
        self.ensure_one()
        motor_informes = self.env["ir.actions.report"].sudo()
        if self.proposito == "facturas":
            if not self.move_id:
                raise UserError(_("Este asistente no tiene un documento asociado."))
            if not self.move_id.exists():
                raise UserError(
                    _(
                        "El documento ya no existe o fue eliminado. "
                        "Cierre el asistente y ábralo de nuevo desde la factura."
                    )
                )
            nombre_informe = "ae360_print.report_ticket_termico"
            ids_registros = self.move_id.ids
        elif self.proposito == "etiquetas":
            producto = self._obtener_producto_product_para_informe_etiqueta_pdf()
            nombre_informe = "ae360_print.report_etiqueta_zpl"
            ids_registros = producto.ids
        else:
            raise UserError(_("Propósito no soportado para PDF: %s") % self.proposito)
        bytes_pdf, _tipo_documento = motor_informes._render_qweb_pdf(
            nombre_informe, res_ids=ids_registros
        )
        return bytes_pdf

    def action_probar_conexion(self):
        self.ensure_one()
        impresora = self.impresora_id
        self.write({"estado_conexion": "probando", "mensaje_resultado": ""})

        if impresora.impresora_agente_id:
            estacion = impresora.impresora_agente_id.client_id
            en_linea = bool(estacion.is_online)
            ultimo = estacion.last_ping
            if (
                not en_linea
                and estacion.state == "active"
                and ultimo
                and (fields.Datetime.now() - ultimo).total_seconds() <= 120
            ):
                en_linea = True
            detalle_ping = ""
            if ultimo:
                detalle_ping = _(
                    "Última señal desde la estación: %(fecha)s (en línea si el ping fue hace menos de 60 s)."
                ) % {"fecha": format_datetime(self.env, ultimo)}
            else:
                detalle_ping = _("Aún no hay registro de ping desde el cliente Windows.")
            mensaje = _(
                "Impresión por agente Windows (no se prueba TCP desde Odoo hacia la impresora). "
                "Estación «%(est)s», cola «%(cola)s». Estado Odoo: %(estado)s. %(ping)s"
            ) % {
                "est": estacion.name,
                "cola": impresora.impresora_agente_id.name,
                "estado": _("conectada") if en_linea else _("sin señal reciente"),
                "ping": detalle_ping,
            }
            estado = "en_linea" if en_linea else "sin_conexion"
            self.write({"estado_conexion": estado, "mensaje_resultado": mensaje})
            return self._action_refrescar_modal()

        ok, mensaje = probar_conexion(
            impresora.ip, impresora.puerto, timeout=impresora.timeout or 15
        )
        estado = "en_linea" if ok else "sin_conexion"
        self.write({"estado_conexion": estado, "mensaje_resultado": mensaje})
        return self._action_refrescar_modal()

    def _obtener_producto_product_para_informe_etiqueta_pdf(self):
        """El informe QWeb de etiqueta está definido sobre ``product.product``."""
        self.ensure_one()
        if self.product_product_id:
            return self.product_product_id
        if self.product_template_id:
            variantes = self.product_template_id.product_variant_ids
            if len(variantes) == 1:
                return variantes[0]
            if len(variantes) > 1:
                raise UserError(
                    _("Seleccione una variante para imprimir la etiqueta en PDF (hay varias variantes).")
                )
            raise UserError(_("La plantilla no tiene variantes para el informe de etiqueta."))
        raise UserError(_("Este asistente no tiene un producto asociado."))

    def _obtener_producto_para_etiqueta(self):
        """Devuelve el registro a usar para generar la etiqueta (variante o plantilla)."""
        if self.product_product_id:
            return self.product_product_id
        if self.product_template_id:
            return self.product_template_id
        raise UserError(_("Este asistente no tiene un producto asociado."))

    def _construir_contenido(self):
        self.ensure_one()
        if self.proposito == "etiquetas":
            producto = self._obtener_producto_para_etiqueta()
            compania = self.env.company
            zpl = compania._ae360_construir_zpl_colilla(producto)
            if not zpl.strip():
                raise UserError(_("No se generó ZPL para imprimir."))
            self.write({"zpl_generado": zpl})
            return zpl

        if self.proposito == "facturas":
            if not self.move_id:
                raise UserError(_("Este asistente no tiene un documento asociado."))
            bytes_ticket = self.move_id._ae360_construir_ticket_escpos()
            return bytes_ticket

        raise UserError(_("Propósito no soportado: %s") % self.proposito)

    def action_imprimir(self):
        self.ensure_one()
        if not self.impresora_id:
            raise UserError(_("Seleccione una impresora."))
        # Impresora de documento (no térmica / no ZPL): PDF por motor de informes, envío directo a cola.
        if not self.impresora_id.usa_salida_en_bytes_brutos():
            try:
                bytes_pdf = self._generar_bytes_pdf_desde_informe()
            except UserError:
                raise
            except Exception as error:  # noqa: BLE001
                self.write(
                    {
                        "mensaje_resultado": _("Error al generar el PDF:\n%s")
                        % (str(error) or error.__class__.__name__),
                        "estado_conexion": "error_contenido",
                    }
                )
                return self._action_refrescar_modal()

            agente = self.impresora_id.impresora_agente_id
            if agente:
                if self.move_id:
                    titulo = self.move_id.name
                elif self.proposito == "etiquetas":
                    titulo = self._obtener_producto_para_etiqueta().display_name
                else:
                    titulo = _("Documento")
                agente.client_id.action_send_job(
                    printer_name=agente.name,
                    content=bytes_pdf,
                    content_type="pdf",
                    title=titulo,
                    printer_id=agente.id,
                )
                tam = len(bytes_pdf) if bytes_pdf else 0
                self._guardar_default_impresora()
                self.write(
                    {
                        "bytes_enviados": tam,
                        "mensaje_resultado": _(
                            "PDF generado por el informe y enviado al agente Windows "
                            "(estación: %(cliente)s, cola: %(cola)s)."
                        )
                        % {"cliente": agente.client_id.name, "cola": agente.name},
                        "estado_conexion": "en_linea",
                    }
                )
            else:
                try:
                    bytes_enviados = drivers.imprimir_documento_pdf(self.impresora_id, bytes_pdf)
                except (OSError, ConnectionError) as error:
                    self.write(
                        {
                            "mensaje_resultado": _("Error de conexión al enviar el PDF:\n%s")
                            % (str(error) or error.__class__.__name__),
                            "estado_conexion": "sin_conexion",
                        }
                    )
                    return self._action_refrescar_modal()
                except UserError as error:
                    self.write(
                        {
                            "mensaje_resultado": _("Error al enviar el PDF:\n%s") % str(error),
                            "estado_conexion": "error_contenido",
                        }
                    )
                    return self._action_refrescar_modal()
                except Exception as error:  # noqa: BLE001
                    self.write(
                        {
                            "mensaje_resultado": _("Error inesperado al enviar el PDF:\n%s")
                            % (str(error) or error.__class__.__name__),
                            "estado_conexion": "error_contenido",
                        }
                    )
                    return self._action_refrescar_modal()
                self._guardar_default_impresora()
                self.write(
                    {
                        "bytes_enviados": int(bytes_enviados or 0),
                        "mensaje_resultado": _(
                            "PDF del informe enviado a «%(nombre)s» (conexión %(metodo)s). Bytes: %(bytes)s"
                        )
                        % {
                            "nombre": self.impresora_id.display_name,
                            "metodo": self.impresora_id.metodo_conexion,
                            "bytes": int(bytes_enviados or 0),
                        },
                        "estado_conexion": "en_linea",
                    }
                )

            if self.proposito == "facturas" and self.move_id:
                self.move_id.write({"ae360_ultima_impresion_ticket": fields.Datetime.now()})

            return self._action_refrescar_modal()
        try:
            contenido = self._construir_contenido()
        except UserError:
            raise
        except Exception as error:  # noqa: BLE001
            self.write(
                {
                    "mensaje_resultado": _("Error al generar contenido:\n%s")
                    % (str(error) or error.__class__.__name__),
                    "estado_conexion": "error_contenido",
                }
            )
            return self._action_refrescar_modal()

        agente = self.impresora_id.impresora_agente_id
        if agente:
            tipo_contenido = "zpl" if self.proposito == "etiquetas" else "raw"
            if isinstance(contenido, str):
                contenido = contenido.encode("utf-8")
            if self.move_id:
                titulo = self.move_id.name
            elif self.proposito == "etiquetas":
                titulo = _("Etiqueta")
            else:
                titulo = _("Ticket")
            agente.client_id.action_send_job(
                printer_name=agente.name,
                content=contenido,
                content_type=tipo_contenido,
                title=titulo,
                printer_id=agente.id,
            )
            tam = len(contenido) if contenido else 0
            self._guardar_default_impresora()
            self.write(
                {
                    "bytes_enviados": tam,
                    "mensaje_resultado": _(
                        "Trabajo enviado al agente Windows (estación: %(cliente)s, cola: %(cola)s).\n"
                        "El programa cliente la imprimirá al recibir el trabajo."
                    )
                    % {"cliente": agente.client_id.name, "cola": agente.name},
                    "estado_conexion": "en_linea",
                }
            )
            if self.proposito == "facturas" and self.move_id:
                self.move_id.write({"ae360_ultima_impresion_ticket": fields.Datetime.now()})
            return self._action_refrescar_modal()

        try:
            bytes_enviados = drivers.imprimir(self.impresora_id, contenido)
        except (OSError, ConnectionError) as error:
            self.write(
                {
                    "mensaje_resultado": _("Error de conexión al imprimir:\n%s")
                    % (str(error) or error.__class__.__name__),
                    "estado_conexion": "sin_conexion",
                }
            )
            return self._action_refrescar_modal()
        except UserError as error:
            msg = str(error.args[0]) if error.args else str(error)
            is_connection = any(
                kw in msg.lower()
                for kw in (
                    "conexión",
                    "conexion",
                    "rechazó",
                    "rechazo",
                    "tiempo de espera",
                    "timeout",
                    "no se pudo enviar",
                    "no se pudo conectar",
                )
            )
            self.write(
                {
                    "mensaje_resultado": _("Error al imprimir:\n%s") % msg,
                    "estado_conexion": "sin_conexion" if is_connection else "error_contenido",
                }
            )
            return self._action_refrescar_modal()
        except Exception as error:  # noqa: BLE001
            self.write(
                {
                    "mensaje_resultado": _("Error inesperado al imprimir:\n%s")
                    % (str(error) or error.__class__.__name__),
                    "estado_conexion": "error_contenido",
                }
            )
            return self._action_refrescar_modal()

        self._guardar_default_impresora()
        self.write(
            {
                "bytes_enviados": int(bytes_enviados or 0),
                "mensaje_resultado": _(
                    "Enviado correctamente a %(nombre)s (%(ip)s:%(puerto)s).\nBytes: %(bytes)s"
                )
                % {
                    "nombre": self.impresora_id.display_name,
                    "ip": self.impresora_id.ip,
                    "puerto": self.impresora_id.puerto,
                    "bytes": int(bytes_enviados or 0),
                },
            }
        )

        if self.proposito == "facturas" and self.move_id:
            self.move_id.write({"ae360_ultima_impresion_ticket": fields.Datetime.now()})

        return self._action_refrescar_modal()

    def action_imprimir_navegador(self):
        """Abre el PDF QWeb en el navegador (acción de informe estándar de Odoo)."""
        self.ensure_one()
        self._guardar_default_impresora()
        return self._obtener_accion_informe_qweb_pdf()
