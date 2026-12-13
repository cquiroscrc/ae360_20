
# -*- coding: utf-8 -*-
"""Estado de catálogos FE (Hacienda / CABYS / ubicaciones) y reglas de bloqueo de interfaz."""


from odoo import _, api, models

from odoo.addons.ae360_fe.cr_fe_services.xsd import xsd_paths


# Umbrales mínimos para considerar importados los catálogos voluminosos o cargados por datos.
MIN_FILAS_CABYS = 200
MIN_FILAS_BARRIO = 500
MIN_FILAS_FORMA_FARMACEUTICA = 3
MIN_FILAS_CODIGO_CATALOGO_FE = 5
MIN_FILAS_TIPO_TRANSACCION = 1
MIN_FILAS_UNIDAD_MEDIDA_FE = 1
MIN_FILAS_TIPO_CODIGO_COMERCIAL_FE = 1
MIN_FILAS_TIPO_DOC_OTROS_CARGOS = 1


class Ae360FeCatalogosEstado(models.AbstractModel):
    _name = "ae360.fe.catalogos.estado"
    _description = "Diagnóstico y bloqueo por catálogos FE incompletos"

    @api.model
    def _param_revision_inicial_completada(self):
        return (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("ae360_fe.catalogos_revision_inicial_completada", "0")
            == "1"
        )

    @api.model
    def marcar_revision_inicial_completada(self):
        """Marca que el responsable completó la revisión inicial (continuar con catálogos incompletos)."""
        self.env["ir.config_parameter"].sudo().set_param(
            "ae360_fe.catalogos_revision_inicial_completada", "1"
        )
        return True

    @api.model
    def semillas_locales_modulo_listas(self):
        """True si XSD empaquetados y tablas semilla del módulo están presentes.

        No exige CABYS ni barrios: esos catálogos se descargan después (asistente o cron)
        y no deben impedir configurar la compañía ni usar el panel AE360 FE.
        """
        directorio_xsd = xsd_paths.directorio_xsd_v44_resuelto()
        xsd_ok = xsd_paths.directorio_tiene_xsd_v44(directorio_xsd)
        Forma = self.env["l10n_cr.forma.farmaceutica"].sudo()
        CodigoCat = self.env["l10n_cr.codigo_catalogo_fe"].sudo()
        TipoTrans = self.env["l10n_cr.tipo_transaccion_fe"].sudo()
        Unidad = self.env["l10n_cr.unidad_medida_fe"].sudo()
        TipoCodCom = self.env["l10n_cr.tipo_codigo_comercial_fe"].sudo()
        TipoDocOc = self.env["l10n_cr.tipo_documento_otros_cargos_fe"].sudo()
        return (
            xsd_ok
            and Forma.search_count([]) >= MIN_FILAS_FORMA_FARMACEUTICA
            and CodigoCat.search_count([]) >= MIN_FILAS_CODIGO_CATALOGO_FE
            and TipoTrans.search_count([]) >= MIN_FILAS_TIPO_TRANSACCION
            and Unidad.search_count([]) >= MIN_FILAS_UNIDAD_MEDIDA_FE
            and TipoCodCom.search_count([]) >= MIN_FILAS_TIPO_CODIGO_COMERCIAL_FE
            and TipoDocOc.search_count([]) >= MIN_FILAS_TIPO_DOC_OTROS_CARGOS
        )

    @api.model
    def catalogos_fe_obligatorios_listos(self):
        """True si XSD, CABYS, ubicaciones y tablas de catálogo FE mínimas están presentes."""
        directorio_xsd = xsd_paths.directorio_xsd_v44_resuelto()
        xsd_ok = xsd_paths.directorio_tiene_xsd_v44(directorio_xsd)

        Cabys = self.env["l10n_cr.cabys.catalog"].sudo()
        Barrio = self.env["l10n_cr.ubicacion.barrio"].sudo()
        Forma = self.env["l10n_cr.forma.farmaceutica"].sudo()
        CodigoCat = self.env["l10n_cr.codigo_catalogo_fe"].sudo()
        TipoTrans = self.env["l10n_cr.tipo_transaccion_fe"].sudo()
        Unidad = self.env["l10n_cr.unidad_medida_fe"].sudo()
        TipoCodCom = self.env["l10n_cr.tipo_codigo_comercial_fe"].sudo()
        TipoDocOc = self.env["l10n_cr.tipo_documento_otros_cargos_fe"].sudo()

        return (
            xsd_ok
            and Cabys.search_count([]) >= MIN_FILAS_CABYS
            and Barrio.search_count([]) >= MIN_FILAS_BARRIO
            and Forma.search_count([]) >= MIN_FILAS_FORMA_FARMACEUTICA
            and CodigoCat.search_count([]) >= MIN_FILAS_CODIGO_CATALOGO_FE
            and TipoTrans.search_count([]) >= MIN_FILAS_TIPO_TRANSACCION
            and Unidad.search_count([]) >= MIN_FILAS_UNIDAD_MEDIDA_FE
            and TipoCodCom.search_count([]) >= MIN_FILAS_TIPO_CODIGO_COMERCIAL_FE
            and TipoDocOc.search_count([]) >= MIN_FILAS_TIPO_DOC_OTROS_CARGOS
        )

    @api.model
    def interfaz_fe_catalogos_bloqueada(self):
        """Bloquea menús FE hasta revisión inicial si faltan catálogos obligatorios."""
        if self.catalogos_fe_obligatorios_listos():
            self.env["ir.config_parameter"].sudo().set_param(
                "ae360_fe.catalogos_revision_inicial_completada", "1"
            )
            return False
        return not self._param_revision_inicial_completada()

    @api.model
    def obtener_texto_diagnostico_catalogos(self):
        """Texto multilínea para el asistente (conteos y sí/no)."""
        lineas = []
        directorio_xsd = xsd_paths.directorio_xsd_v44_resuelto()
        xsd_ok = xsd_paths.directorio_tiene_xsd_v44(directorio_xsd)
        lineas.append(
            _("XSD v4.4 en «%(ruta)s»: %(estado)s")
            % {"ruta": directorio_xsd, "estado": _("OK") if xsd_ok else _("FALTA o incompleto")}
        )

        def cnt(modelo):
            return self.env[modelo].sudo().search_count([])

        lineas.append(
            _("CABYS (mín. %(m)s): %(n)s registros")
            % {"m": MIN_FILAS_CABYS, "n": cnt("l10n_cr.cabys.catalog")}
        )
        lineas.append(
            _("Barrios CR (mín. %(m)s): %(n)s registros")
            % {"m": MIN_FILAS_BARRIO, "n": cnt("l10n_cr.ubicacion.barrio")}
        )
        lineas.append(
            _("Formas farmacéuticas (mín. %(m)s): %(n)s")
            % {"m": MIN_FILAS_FORMA_FARMACEUTICA, "n": cnt("l10n_cr.forma.farmaceutica")}
        )
        lineas.append(
            _("Códigos catálogo FE (mín. %(m)s): %(n)s")
            % {"m": MIN_FILAS_CODIGO_CATALOGO_FE, "n": cnt("l10n_cr.codigo_catalogo_fe")}
        )
        lineas.append(
            _("Tipos transacción FE: %(n)s") % {"n": cnt("l10n_cr.tipo_transaccion_fe")}
        )
        lineas.append(_("Unidades medida FE: %(n)s") % {"n": cnt("l10n_cr.unidad_medida_fe")})
        lineas.append(
            _("Tipos código comercial FE: %(n)s") % {"n": cnt("l10n_cr.tipo_codigo_comercial_fe")}
        )
        lineas.append(
            _("Tipos documento otros cargos: %(n)s")
            % {"n": cnt("l10n_cr.tipo_documento_otros_cargos_fe")}
        )
        lineas.append("")
        if self.catalogos_fe_obligatorios_listos():
            lineas.append(_("Estado global: listo para operar con FE (catálogos mínimos)."))
        else:
            lineas.append(
                _(
                    "Estado global: faltan datos. Use las descargas desde Hacienda o importe archivos. "
                    "Si acepta continuar sin completar todo, use «Marcar revisión inicial completada»."
                )
            )
        return "\n".join(lineas)


    @api.model
    def obtener_diagnostico_html(self):
        """HTML estructurado para el widget del asistente."""
        from markupsafe import Markup

        directorio_xsd = xsd_paths.directorio_xsd_v44_resuelto()
        xsd_ok = xsd_paths.directorio_tiene_xsd_v44(directorio_xsd)

        def cnt(modelo):
            return self.env[modelo].sudo().search_count([])

        filas = [
            (_("Esquemas XSD v4.4"), directorio_xsd, _("OK") if xsd_ok else "0", 1, xsd_ok),
            (_("Catálogo CABYS"), _("BCCR (XLSX)"), cnt("l10n_cr.cabys.catalog"), MIN_FILAS_CABYS,
             cnt("l10n_cr.cabys.catalog") >= MIN_FILAS_CABYS),
            (_("Ubicaciones CR"), _("Hacienda (XLSX)"), cnt("l10n_cr.ubicacion.barrio"), MIN_FILAS_BARRIO,
             cnt("l10n_cr.ubicacion.barrio") >= MIN_FILAS_BARRIO),
            (_("Formas farmacéuticas"), _("Nota 9"), cnt("l10n_cr.forma.farmaceutica"), MIN_FILAS_FORMA_FARMACEUTICA,
             cnt("l10n_cr.forma.farmaceutica") >= MIN_FILAS_FORMA_FARMACEUTICA),
            (_("Códigos catálogo FE"), _("Datos módulo"), cnt("l10n_cr.codigo_catalogo_fe"), MIN_FILAS_CODIGO_CATALOGO_FE,
             cnt("l10n_cr.codigo_catalogo_fe") >= MIN_FILAS_CODIGO_CATALOGO_FE),
            (_("Tipos transacción"), _("Nota 22"), cnt("l10n_cr.tipo_transaccion_fe"), MIN_FILAS_TIPO_TRANSACCION,
             cnt("l10n_cr.tipo_transaccion_fe") >= MIN_FILAS_TIPO_TRANSACCION),
            (_("Unidades medida FE"), _("Nota 15"), cnt("l10n_cr.unidad_medida_fe"), MIN_FILAS_UNIDAD_MEDIDA_FE,
             cnt("l10n_cr.unidad_medida_fe") >= MIN_FILAS_UNIDAD_MEDIDA_FE),
            (_("Tipos código comercial"), _("Nota 12"), cnt("l10n_cr.tipo_codigo_comercial_fe"), MIN_FILAS_TIPO_CODIGO_COMERCIAL_FE,
             cnt("l10n_cr.tipo_codigo_comercial_fe") >= MIN_FILAS_TIPO_CODIGO_COMERCIAL_FE),
            (_("Tipos doc. otros cargos"), _("Nota 16"), cnt("l10n_cr.tipo_documento_otros_cargos_fe"), MIN_FILAS_TIPO_DOC_OTROS_CARGOS,
             cnt("l10n_cr.tipo_documento_otros_cargos_fe") >= MIN_FILAS_TIPO_DOC_OTROS_CARGOS),
        ]

        todo_ok = all(f[4] for f in filas)
        if todo_ok:
            badge = '<span class="badge text-bg-success"><i class="fa fa-check me-1"/>Listo para operar</span>'
        else:
            badge = '<span class="badge text-bg-warning"><i class="fa fa-exclamation-triangle me-1"/>Catálogos incompletos</span>'

        rows = ""
        for nombre, detalle, valor, minimo, ok in filas:
            ic = '<i class="fa fa-check-circle text-success"/>' if ok else '<i class="fa fa-times-circle text-danger"/>'
            rows += (
                f'<tr><td class="ps-2 text-center" style="width:28px">{ic}</td>'
                f'<td><strong>{nombre}</strong><br/><small class="text-muted">{detalle}</small></td>'
                f'<td class="text-end pe-2" style="width:80px">{valor}</td>'
                f'<td class="text-end pe-2 text-muted" style="width:70px">\u2265 {minimo}</td></tr>'
            )

        html = (
            f'<div class="d-flex align-items-center gap-2 mb-3">'
            f'<span class="fw-bold">Estado:</span> {badge}</div>'
            f'<table class="table table-sm table-hover mb-0" style="font-size:.92em">'
            f'<thead class="table-light"><tr>'
            f'<th></th><th>Catálogo</th>'
            f'<th class="text-end pe-2">Registros</th>'
            f'<th class="text-end pe-2">Mínimo</th>'
            f'</tr></thead><tbody>{rows}</tbody></table>'
        )
        return Markup(html)

    @api.model
    def obtener_estado_para_cliente(self):
        """Respuesta ORM para el panel (tras cerrar asistente sin recargar sesión)."""
        bloqueado = self.interfaz_fe_catalogos_bloqueada()
        return {
            "bloqueado": bloqueado,
            "mensaje": _(
                "Los catálogos FE obligatorios no están completos o no se ha completado la revisión inicial. "
                "Abra «Catálogos FE» → «Inicializar catálogos FE» en la app AE360 FE."
            )
            if bloqueado
            else "",
            "diagnostico": self.obtener_texto_diagnostico_catalogos(),
        }
