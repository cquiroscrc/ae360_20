/** @odoo-module **/

/**
 * Dashboard de Facturación Electrónica CR (versión original con KPIs y tabla).
 * Restaurado desde el histórico `cr_electronic_invoice`; vive en `ae360_fe`.
 * Client action: tag `fe_cr.Dashboard` (ir.actions.client).
 */

import { Component, proxy, onMounted, onWillUnmount, onWillStart, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { user } from "@web/core/user";
import { session } from "@web/session";
import { Many2One } from "@web/views/fields/many2one/many2one";
import { formatearXmlLegible } from "@ae360_fe/fe_xml_format/fe_xml_format";

const POLL_INTERVAL_MS = 60_000;
const XMLID_MENU_APP_FE = "ae360_fe.menu_ae360_fe_app_raiz";
const NOMBRE_MENU_APP_FE = "AE360 FE";

function fechaLocalIso() {
    const d = new Date();
    const t = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
    return t.toISOString().slice(0, 10);
}

/** Usuario con idioma español (es, es_CR, es_419, …). */
function _idiomaEsUsuario() {
    const lang = (user.lang || session.user_context?.lang || "").toLowerCase();
    return lang.startsWith("es");
}

/**
 * Texto de UI según idioma del usuario (Preferencias → Idioma).
 * es_* → español explícito; resto → _t(en) (inglés / traducciones PO).
 */
function _tFe(en, es) {
    return _idiomaEsUsuario() ? es : _t(en);
}

const ESTADO_LABELS_ES = {
    na: "Sin enviar",
    pendiente: "Pendiente envío",
    en_cola: "En cola",
    enviado: "Enviado",
    procesando: "Procesando",
    aceptado: "Aceptado",
    aceptado_par: "Aceptado parcial",
    rechazado: "Rechazado",
    contingencia: "Contingencia",
    error: "Error",
    nuevo: "Nuevo",
    borrador: "Factura en borrador",
    aceptado_p: "Aceptado parcial",
    respondido: "Respondido",
};
const ESTADO_LABELS_EN = {
    na: "Not sent",
    pendiente: "Pending send",
    en_cola: "Queued",
    enviado: "Sent",
    procesando: "Processing",
    aceptado: "Accepted",
    aceptado_par: "Partially accepted",
    rechazado: "Rejected",
    contingencia: "Contingency",
    error: "Error",
    nuevo: "New",
    borrador: "Draft invoice",
    aceptado_p: "Partially accepted",
    respondido: "Responded",
};
/** Opciones de pill «Estado» por tabla del dashboard (valor vacío = Todos). */
const FILTROS_ESTADO_POR_TABLA = {
    colas: ["", "pendiente", "en_cola", "enviado", "procesando", "contingencia", "error"],
    enviados: ["", "pendiente", "en_cola", "enviado", "procesando", "aceptado", "rechazado", "contingencia", "error"],
    recibidos: ["", "nuevo", "borrador", "aceptado", "aceptado_p", "rechazado", "respondido", "error"],
    errores: ["", "rechazado", "error"],
    errores_resumen: ["", "rechazado", "error"],
    hacienda: ["", "OK", "ERROR"],
};

function estadoInicialFiltrosTablas() {
    const vacio = {
        busqueda: "",
        estado: "",
        estados: [],
        partner: "",
        partner_ids: [],
        partner_busqueda: "",
        tipo: "",
        tipos: [],
        canal: "",
        operacion: "",
        operaciones: [],
    };
    return {
        colas: { ...vacio },
        enviados: { ...vacio },
        recibidos: { ...vacio },
        errores: { ...vacio },
        errores_resumen: { ...vacio },
        hacienda: { ...vacio },
    };
}

const ETIQUETAS_TIPO_COMPROBANTE_FE = {
    "01": "Factura electrónica",
    "02": "Nota de débito electrónica",
    "03": "Nota de crédito electrónica",
    "04": "Tiquete electrónico",
    "08": "Factura electrónica de compra",
    "09": "Factura electrónica de exportación",
};

const OPERADORES_FILTRO_COLUMNA = {
    text: [
        { valor: "contains", etiqueta: "Contiene", corto: "∋" },
        { valor: "not_contains", etiqueta: "No contiene", corto: "∌" },
        { valor: "eq", etiqueta: "Igual a", corto: "=" },
        { valor: "neq", etiqueta: "Distinto de", corto: "≠" },
        { valor: "starts", etiqueta: "Empieza por", corto: "a…" },
        { valor: "ends", etiqueta: "Termina en", corto: "…z" },
    ],
    number: [
        { valor: "eq", etiqueta: "Igual a", corto: "=" },
        { valor: "neq", etiqueta: "Distinto de", corto: "≠" },
        { valor: "gt", etiqueta: "Mayor que", corto: ">" },
        { valor: "gte", etiqueta: "Mayor o igual", corto: "≥" },
        { valor: "lt", etiqueta: "Menor que", corto: "<" },
        { valor: "lte", etiqueta: "Menor o igual", corto: "≤" },
    ],
    date: [
        { valor: "contains", etiqueta: "Contiene", corto: "∋" },
        { valor: "eq", etiqueta: "Igual a", corto: "=" },
        { valor: "gte", etiqueta: "Desde", corto: "≥" },
        { valor: "lte", etiqueta: "Hasta", corto: "≤" },
    ],
};

const COLUMNAS_FILTRO_ENVIOS = [
    { campo: "receptor", tipo: "text", filtro: "text", titulo: "Receptor", placeholder: "Filtrar…" },
    { campo: "fecha_documento", tipo: "text", filtro: "date", titulo: "Fecha documento", placeholder: "Fecha…" },
    { campo: "fecha_envio", tipo: "text", filtro: "date", titulo: "Fecha envío", placeholder: "Fecha…" },
    { campo: "factura", tipo: "text", filtro: "text", titulo: "Factura", placeholder: "Filtrar…" },
    { campo: "consecutivo", tipo: "text", filtro: "text", titulo: "Consecutivo", placeholder: "Filtrar…" },
    { campo: "tipo", tipo: "text", filtro: "text", titulo: "Tipo", placeholder: "Filtrar…" },
    { campo: "serv_gravados", tipo: "text", filtro: "number", titulo: "Serv Gravados", clase: "text-end", placeholder: "Monto…" },
    { campo: "serv_exentos", tipo: "text", filtro: "number", titulo: "Serv Exentos", clase: "text-end", placeholder: "Monto…" },
    { campo: "merc_gravadas", tipo: "text", filtro: "number", titulo: "Merc Gravadas", clase: "text-end", placeholder: "Monto…" },
    { campo: "merc_exentas", tipo: "text", filtro: "number", titulo: "Merc Exentas", clase: "text-end", placeholder: "Monto…" },
    { campo: "total_gravado", tipo: "text", filtro: "number", titulo: "Total Gravado", clase: "text-end", placeholder: "Monto…" },
    { campo: "total_exento", tipo: "text", filtro: "number", titulo: "Total Exento", clase: "text-end", placeholder: "Monto…" },
    { campo: "total_venta", tipo: "text", filtro: "number", titulo: "Total Venta", clase: "text-end", placeholder: "Monto…" },
    { campo: "total_descuentos", tipo: "text", filtro: "number", titulo: "Total Descuentos", clase: "text-end", placeholder: "Monto…" },
    { campo: "total_venta_neta", tipo: "text", filtro: "number", titulo: "Total Venta Neta", clase: "text-end", placeholder: "Monto…" },
    { campo: "total_impuesto", tipo: "text", filtro: "number", titulo: "Total Impuesto", clase: "text-end", placeholder: "Monto…" },
    { campo: "total_comprobante", tipo: "text", filtro: "number", titulo: "Total Comprobante", clase: "text-end", placeholder: "Monto…" },
    { campo: "estado", tipo: "text", filtro: "text", titulo: "Estado Hacienda", placeholder: "Filtrar…" },
    { campo: "contiene_error", tipo: "bool", filtro: "bool", titulo: "Contiene Error", clase: "text-center", placeholder: "Contiene error" },
    { campo: "error_hacienda", tipo: "bool", filtro: "bool", titulo: "Error Hacienda", clase: "text-center", placeholder: "Error Hacienda" },
    { campo: "error_sistema", tipo: "bool", filtro: "bool", titulo: "Error Sistema", clase: "text-center", placeholder: "Error sistema" },
    { campo: "enviado", tipo: "bool", filtro: "bool", titulo: "Enviado", clase: "text-center", placeholder: "Enviado" },
    { campo: "respuesta", tipo: "text", filtro: "text", titulo: "Respuesta Hacienda", placeholder: "Filtrar…" },
    { campo: "archivos", tipo: "none", filtro: "none", titulo: "Archivos", clase: "text-end", ordenable: false },
];

const CAMPOS_MONTO_ORDEN_ENVIOS = {
    serv_gravados: "resumen_totalservgravados",
    serv_exentos: "resumen_totalservexentos",
    merc_gravadas: "resumen_totalmercanciasgravadas",
    merc_exentas: "resumen_totalmercanciasexentas",
    total_gravado: "resumen_totalgravado",
    total_exento: "resumen_totalexento",
    total_venta: "resumen_totalventa",
    total_descuentos: "resumen_totaldescuentos",
    total_venta_neta: "resumen_totalventaneta",
    total_impuesto: "resumen_totalimpuesto",
};

const PASOS_EMISION_PLANTILLA = [
    { id: "validar", label: "Validar documento y compañía" },
    { id: "xml", label: "Construir XML del comprobante" },
    { id: "xsd", label: "Validar XML (XSD / reglas Hacienda)" },
    { id: "firmar", label: "Firmar XML (.p12)" },
    { id: "hacienda", label: "Enviar a Hacienda" },
    { id: "pdf", label: "Generar PDF de representación" },
];

function estadoInicialModalEmision() {
    return {
        abierto: false,
        moveId: null,
        moveName: "",
        cargando: false,
        terminado: false,
        exito: false,
        pestana: "seguimiento",
        pasos: PASOS_EMISION_PLANTILLA.map((p) => ({ ...p, state: "pending", message: "" })),
        mensajeError: "",
        pdfDataUrl: "",
        tienePdf: false,
        xmlEnvio: "",
        xmlEnvioFormateado: "",
        xmlRespuesta: "",
        xmlRespuestaFormateado: "",
        respuestaResumen: [],
        tieneRespuestaHacienda: false,
    };
}

function estadoInicialModalDocumentos() {
    return {
        abierto: false,
        moveId: null,
        moveName: "",
        cargando: false,
        pestana: "pdf",
        pdfDataUrl: "",
        tienePdf: false,
        xmlEnvio: "",
        tieneXmlEnvio: false,
        xmlRespuesta: "",
        xmlRespuestaFormateado: "",
        tieneXmlRespuesta: false,
        respuestaResumen: [],
        tieneRespuestaResumen: false,
        tieneRespuestaHacienda: false,
        mensajeVacio: "",
    };
}

const ESTADO_CLASS = {
    aceptado: "badge text-bg-success",
    aceptado_par: "badge text-bg-success",
    enviado: "badge text-bg-info",
    procesando: "badge text-bg-info",
    en_cola: "badge text-bg-secondary",
    pendiente: "badge text-bg-secondary",
    rechazado: "badge text-bg-danger",
    error: "badge text-bg-danger",
    contingencia: "badge text-bg-warning",
    na: "badge text-bg-light",
    nuevo: "badge text-bg-secondary",
    borrador: "badge text-bg-info",
    aceptado_p: "badge text-bg-success",
    respondido: "badge text-bg-primary",
};

export class FEDashboard extends Component {
    static template = "ae360_fe.FEDashboard";
    props = useProps({ ...standardActionServiceProps });
    static components = { Many2One };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.menu = useService("menu");
        this.notification = useService("notification");
        this.fePanelM2oStrings = {
            ciiu: _tFe(
                "Economic activity (CIIU 4 FE / TRIBU-CR)",
                "Actividad económica (CIIU 4 FE / TRIBU-CR)",
            ),
            provincia: _tFe("Province", "Provincia"),
            canton: _tFe("Canton", "Cantón"),
            distrito: _tFe("District", "Distrito"),
            barrio: _tFe("Neighborhood", "Barrio"),
            feCode: _tFe("FE code:", "Código FE:"),
            search: _tFe("Search…", "Buscar…"),
        };
        this.feCertPinUi = {
            hintSaved: _tFe(
                "A PIN is already stored for this company. It is never shown again for security. " +
                    "Leave this field empty and click «Validate certificate» to use the stored PIN, " +
                    "or type a new PIN and save to replace it.",
                "Ya hay un PIN guardado para esta compañía. Por seguridad no se vuelve a mostrar. " +
                    "Deje el campo vacío y pulse «Validar certificado» para usar el PIN guardado, " +
                    "o escriba un PIN nuevo y guarde con «Guardar emisor» para reemplazarlo.",
            ),
            hintNoPin: _tFe(
                "Enter the certificate PIN and click «Save issuer» so it is stored on the server. " +
                    "Until then, you can type the PIN here and validate without saving.",
                "Escriba el PIN del certificado y pulse «Guardar emisor» para guardarlo en el servidor. " +
                    "Hasta entonces puede escribir el PIN aquí y validar sin guardar.",
            ),
        };
        /** Textos de chrome del panel (pestañas, cabecera, acciones principales). */
        this.ui = {
            catalogosPendientes: _tFe("FE catalogs pending.", "Catálogos FE pendientes."),
            initCatalogos: _tFe("Initialize catalogs", "Inicializar catálogos"),
            desde: _tFe("From", "Desde"),
            hasta: _tFe("To", "Hasta"),
            buscar: _tFe("Search", "Buscar"),
            instalador: _tFe("Installer", "Instalador"),
            reintentarContingencia: _tFe("Retry contingency", "Reintentar contingencia"),
            modulo: _tFe("Module", "Módulo"),
            panel: _tFe("Panel", "Panel"),
            facturas: _tFe("Invoices", "Facturas"),
            configuracion: _tFe("Configuration", "Configuración"),
            emisor: _tFe("Issuer", "Emisor"),
            reception: _tFe("Reception", "Reception"),
            cargando: _tFe("Loading data…", "Cargando datos…"),
            errores: _tFe("Errors", "Errores"),
            colas: _tFe("Queues", "Colas"),
            consecutivos: _tFe("Sequences", "Consecutivos"),
            credenciales: _tFe("Credentials", "Credenciales"),
            registroEnvios: _tFe("Outbound log", "Registro Envíos"),
            registroRecepciones: _tFe("Inbound log", "Registro Recepciones"),
            catalogos: _tFe("Catalogs", "Catálogos"),
            consecutivosTitulo: _tFe("Sequences and numbering", "Consecutivos y numeración"),
            actualizar: _tFe("Refresh", "Actualizar"),
            configFeTitulo: _tFe("FE configuration", "Configuración FE"),
            configHabilitacion: _tFe("Enablement and environment", "Habilitación y ambiente"),
            fuentesCatalogo: _tFe("Catalog sources", "Fuentes de catálogo"),
            syncUbicaciones: _tFe("Location sync", "Sincronización de ubicaciones"),
            credencialesAtv: _tFe("ATV credentials", "Credenciales ATV"),
            catalogosMantenimiento: _tFe("Catalogs and maintenance", "Catálogos y mantenimiento"),
            cargandoConsecutivos: _tFe("Loading sequences…", "Cargando consecutivos…"),
        };

        this.state = proxy({
            recepcionInstalado: false,
            esAdministrador: false,
            /** Puede abrir configuración FE, consecutivos, CABYS/ubicaciones desde el panel (no solo admin sistema). */
            puedeConfiguracionFe: false,
            /** Misma regla que en Python: admin sistema o responsable de contabilidad (sincronizar CABYS / ubicaciones CR). */
            puedeSincronizarFuentesExternas: false,
            sincronizacionCabysEnCurso: false,
            sincronizacionCiiuEnCurso: false,
            sincronizacionUbicacionesEnCurso: false,
            sincronizacionXsdHaciendaEnCurso: false,
            sincronizacionFormaFarmaEnCurso: false,
            /** Solo mostrar la barra interna cuando Pine/Odoo no pintan la subnav de la app. */
            mostrarMenuInterno: true,
            /** Texto de versión instalada (ir.module.module) o vacío hasta cargar */
            versionModulo: "",
            fechaDesde: fechaLocalIso(),
            fechaHasta: fechaLocalIso(),
            loading: true,
            kpis: {
                enviadas_hoy: 0,
                aceptadas_hoy: 0,
                contingencia: 0,
                rechazadas: 0,
                error: 0,
                pendientes: 0,
                tasa_aceptacion: 0,
            },
            ultimosEnviados: [],
            ultimosEnviadosNota: "",
            filtrosTablas: estadoInicialFiltrosTablas(),
            filtrosColumnasEnviados: {},
            ordenEnviados: { campo: "", direccion: "asc" },
            ultimosRecibidos: [],
            alertas: [],
            estadoHacienda: {
                entornos: [],
                fuente: "",
                url_documentacion: "",
                texto_aviso: "",
                credenciales_atv_configuradas: false,
            },
            erroresFrecuentes: [],
            erroresResumen: [],
            estadoColas: {
                pendiente: 0,
                en_cola: 0,
                enviado: 0,
                procesando: 0,
                contingencia: 0,
                error: 0,
                items: [],
                cronEmision: {
                    activo: false,
                    intervaloTexto: "",
                    proximaEjecucion: "",
                },
            },
            colaProcesando: false,
            modalEmision: estadoInicialModalEmision(),
            modalDocumentos: estadoInicialModalDocumentos(),
            /** Formulario de configuración FE (sincronizado con compañía + ICP si admin). */
            panelConfigCargado: false,
            panelConfigGuardando: false,
            panelConfig: {
                l10n_cr_fe_habilitado: false,
                l10n_cr_fe_ambiente: "staging",
                l10n_cr_fe_usuario_atv: "",
                l10n_cr_fe_contrasena_atv: "",
                l10n_cr_fe_waf_cookie: "",
                hay_cookie_waf_guardada: false,
                muestra_contrasena_atv_en_panel: false,
                hay_contrasena_atv_guardada: false,
                muestra_catalogos_admin: false,
                ae360_fe_cabys_source_url: "",
                ae360_fe_ubicacion_cr_codificacion_url: "",
                ae360_fe_ubicacion_cr_sync_timeout: 120,
                ae360_fe_ubicacion_cr_sync_enabled: true,
                ae360_fe_ciiu_correspondencia_url: "",
                country_id: false,
                l10n_cr_fe_cedula_tipo: "02",
                vat: "",
                l10n_cr_fe_actividad_id: false,
                l10n_cr_fe_actividad_id_display_name: false,
                l10n_cr_fe_actividad: "",
                l10n_cr_fe_sucursal_id: false,
                l10n_cr_fe_caja_id: false,
                lista_sucursales_fe: [],
                lista_cajas_fe: [],
                l10n_cr_ubicacion_provincia_id: false,
                l10n_cr_ubicacion_provincia_id_display_name: false,
                l10n_cr_ubicacion_canton_id: false,
                l10n_cr_ubicacion_canton_id_display_name: false,
                l10n_cr_ubicacion_distrito_id: false,
                l10n_cr_ubicacion_distrito_id_display_name: false,
                l10n_cr_barrio_id: false,
                l10n_cr_barrio_id_display_name: false,
                l10n_cr_provincia: "1",
                l10n_cr_canton: "01",
                l10n_cr_distrito: "01",
                l10n_cr_barrio: "",
                l10n_cr_fe_timeout: 10,
                l10n_cr_fe_max_reintentos: 3,
                l10n_cr_fe_validar_xml_xsd: true,
                lista_paises: [],
                lista_tipo_identificacion_cr: [],
                l10n_cr_fe_certificado_registrado: false,
                l10n_cr_fe_certificado_tamano_bytes: 0,
                l10n_cr_fe_certificado_fname: "",
                l10n_cr_fe_cert_vencimiento: "",
                l10n_cr_fe_cert_subject: "",
                l10n_cr_fe_cert_metadatos_servidor_ok: false,
                l10n_cr_fe_certificado_base64: "",
                l10n_cr_fe_certificado_limpiar: false,
                l10n_cr_fe_pin_certificado: "",
                hay_pin_certificado_guardada: false,
            },
            procesandoInspeccionCertificado: false,
            ultimaInspeccionCertificadoDatos: null,
            /** Recepción (módulo ae360_fe_reception): respuesta automática por compañía. */
            panelRecepcionCargado: false,
            panelRecepcionGuardando: false,
            panelRecepcion: {
                l10n_cr_fe_habilitado: false,
                l10n_ae360_fe_reception_auto_enabled: false,
                l10n_ae360_fe_reception_auto_default_policy: "manual",
                l10n_ae360_fe_reception_auto_only_mapped_partner: true,
                l10n_ae360_fe_reception_auto_max_amount_crc: 0,
                l10n_ae360_fe_reception_auto_reason_accept: "",
                l10n_ae360_fe_reception_auto_reason_partial: "",
                l10n_ae360_fe_reception_auto_reason_reject: "",
            },
            /** Pestaña principal activa: "panel" | "errores" | "colas" | "registro_envios" | "registro_recepciones" | "consecutivos" | "config_fe" | "credenciales_fe" | "emisor_fe" | "recepcion_auto" | "catalogos" */
            pestanaPrincipal: "panel",
            /** Subpestaña dentro de "Reception": "grid" | "automatica". */
            pestanaReceptionActiva: "grid",
            /** Catálogos FE incompletos y sin revisión inicial (alineado con session_info). */
            interfazFeCatalogosBloqueada: false,
            mensajeBloqueoCatalogosFe: "",
            /** HTML WAF devuelto por la última «Probar conexión» (pasos con cuerpo HTML). */
            pruebaHaciendaWafHtml: [],
            pruebaHaciendaWafIndice: 0,
            modalHtmlWafVisible: false,
            pruebaHaciendaVistaHtmlModo: "preview",
            pruebaHaciendaResultado: null,
            modalPruebaConexionVisible: false,
            consecutivosFilas: [],
            consecutivosSucursales: [],
            consecutivosCajas: [],
            consecutivosCargando: false,
            consecutivosGuardandoId: false,
            consecutivosArbolSucursales: {},
            consecutivosArbolCajas: {},
            modalConsecutivo: {
                visible: false,
                tipo: "sucursal",
                modo: "crear",
                sucursal_id: false,
                caja_id: false,
                nombre: "",
                numero: 1,
                guardando: false,
            },
        });

        this._pollTimer = null;

        onWillStart(async () => {
            const ctx = this.props.action?.context || {};
            if (ctx.ae360_fe_version) {
                this.state.versionModulo = String(ctx.ae360_fe_version);
            }

            const cantidad = await this.orm.searchCount("ir.module.module", [
                ["name", "=", "ae360_fe_reception"],
                ["state", "=", "installed"],
            ]);
            this.state.recepcionInstalado = cantidad > 0;
            this.state.esAdministrador = await user.hasGroup("base.group_system");
            const esResponsableConta = await user.hasGroup("account.group_account_manager");
            const esFacturacion = await user.hasGroup("account.group_account_invoice");
            this.state.puedeConfiguracionFe =
                this.state.esAdministrador || esResponsableConta || esFacturacion;
            this.state.puedeSincronizarFuentesExternas =
                this.state.esAdministrador || esResponsableConta;
            try {
                const modulos = await this.orm.searchRead(
                    "ir.module.module",
                    [["name", "=", "ae360_fe"]],
                    ["latest_version", "installed_version"],
                    { limit: 1 },
                );
                if (modulos.length) {
                    const mod = modulos[0];
                    const instalada =
                        mod.installed_version ||
                        mod.latest_version ||
                        "";
                    if (instalada) {
                        this.state.versionModulo = instalada;
                    }
                }
            } catch (e) {
                console.debug("AE360 FE: no se pudo leer la versión de ae360_fe", e);
            }
            await this._cargarPanelConfig();
            await this._cargarPanelRecepcion();
            try {
                const estadoCatalogos = await this.orm.call(
                    "ae360.fe.catalogos.estado",
                    "obtener_estado_para_cliente",
                    [],
                );
                this.state.interfazFeCatalogosBloqueada = Boolean(estadoCatalogos.bloqueado);
                this.state.mensajeBloqueoCatalogosFe = estadoCatalogos.mensaje || "";
                session.ae360_fe_catalogos_bloqueado = this.state.interfazFeCatalogosBloqueada;
            } catch (e) {
                console.debug("AE360 FE: estado catálogos FE", e);
            }
        });

        onMounted(() => {
            this.env.config.setDisplayName(this.props.action.name || _t("AE360 FE"));
            this._forzarAppActualSiFalta();
            this._actualizarVisibilidadMenuInterno();
            this._cargarDatos({ silent: false });
            this._pollTimer = setInterval(() => this._cargarDatos({ silent: true }), POLL_INTERVAL_MS);
            this._keydownEscapeHandler = (ev) => this._onEscapeModales(ev);
            window.addEventListener("keydown", this._keydownEscapeHandler);
        });

        onWillUnmount(() => {
            if (this._pollTimer) {
                clearInterval(this._pollTimer);
            }
            if (this._keydownEscapeHandler) {
                window.removeEventListener("keydown", this._keydownEscapeHandler);
            }
        });
    }

    _actualizarVisibilidadMenuInterno() {
        // Pine renderiza el subnav solo si hay secciones del app (currentAppSections.length).
        // Si existe y tiene contenido, evitamos duplicar navegación dentro del dashboard.
        const evaluar = () => {
            const subnav = document.querySelector(".my_theme_subnav .o_menu_sections");
            const tieneSubnav = Boolean(subnav && subnav.children && subnav.children.length > 0);
            this.state.mostrarMenuInterno = !tieneSubnav;
        };
        // En algunos flujos el navbar termina de renderizar después de montar la acción.
        evaluar();
        setTimeout(evaluar, 0);
        setTimeout(evaluar, 250);
    }

    _forzarAppActualSiFalta() {
        // Caso típico: entrar por /odoo/action-XXXX no fija currentAppId, por lo que Pine no pinta my_theme_subnav.
        // No dependemos del xmlid: en bases migradas/copias el menú puede existir sin ir.model.data.
        try {
            const actual = this.menu.getCurrentApp();
            if (actual?.xmlid === XMLID_MENU_APP_FE || actual?.name === NOMBRE_MENU_APP_FE) {
                return;
            }
            const apps = this.menu.getApps() || [];
            const appFe =
                apps.find((app) => app.xmlid === XMLID_MENU_APP_FE) ||
                apps.find((app) => app.name === NOMBRE_MENU_APP_FE) ||
                apps.find((app) => (app.webIconData || app.webIcon || "").toString().includes("ae360_fe"));
            if (appFe) {
                this.menu.setCurrentMenu(appFe);
                // Re-evaluar subnav cuando el navbar haya reaccionado.
                setTimeout(() => this._actualizarVisibilidadMenuInterno(), 0);
                setTimeout(() => this._actualizarVisibilidadMenuInterno(), 250);
            }
        } catch (e) {
            console.debug("AE360 FE: no se pudo fijar el menú actual", e);
        }
    }

    /** Usado por la plantilla OWL (método explícito; más fiable que getter en QWeb). */
    obtenerDatosListos() {
        return this.state.loading === false;
    }

    interfazFeCatalogosRestringida() {
        return this.state.interfazFeCatalogosBloqueada === true;
    }

    abrirAsistenteInicializacionCatalogos() {
        this.action.doAction("ae360_fe.action_ae360_fe_inicializacion_catalogos_wizard");
    }


    async _cargarPanelRecepcion() {
        if (!this.state.recepcionInstalado || !this.state.puedeConfiguracionFe) {
            this.state.panelRecepcionCargado = true;
            return;
        }
        try {
            const datos = await this.orm.call("ae360.fe.reception.panel", "obtener_valores_panel_recepcion", []);
            Object.assign(this.state.panelRecepcion, datos);
        } catch (e) {
            console.error("AE360 FE: error cargando panel de recepción", e);
            this.notification.add(
                _tFe("Could not load reception settings (update the ae360_fe_reception module).", "No se pudo cargar la configuración de recepción (actualice el módulo ae360_fe_reception)."),
                { type: "warning" },
            );
        } finally {
            this.state.panelRecepcionCargado = true;
        }
    }

    _valoresRecepcionParaGuardar() {
        const rec = this.state.panelRecepcion;
        return {
            l10n_ae360_fe_reception_auto_enabled: Boolean(rec.l10n_ae360_fe_reception_auto_enabled),
            l10n_ae360_fe_reception_auto_default_policy: rec.l10n_ae360_fe_reception_auto_default_policy || "manual",
            l10n_ae360_fe_reception_auto_only_mapped_partner: Boolean(rec.l10n_ae360_fe_reception_auto_only_mapped_partner),
            l10n_ae360_fe_reception_auto_max_amount_crc: Number(rec.l10n_ae360_fe_reception_auto_max_amount_crc) || 0,
            l10n_ae360_fe_reception_auto_reason_accept: rec.l10n_ae360_fe_reception_auto_reason_accept ?? "",
            l10n_ae360_fe_reception_auto_reason_partial: rec.l10n_ae360_fe_reception_auto_reason_partial ?? "",
            l10n_ae360_fe_reception_auto_reason_reject: rec.l10n_ae360_fe_reception_auto_reason_reject ?? "",
        };
    }

    async guardarPanelRecepcion() {
        if (!this.state.recepcionInstalado || !this.state.puedeConfiguracionFe) {
            return;
        }
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(_tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."), { type: "warning" });
            return;
        }
        this.state.panelRecepcionGuardando = true;
        try {
            await this.orm.call("ae360.fe.reception.panel", "guardar_valores_panel_recepcion", [
                this._valoresRecepcionParaGuardar(),
            ]);
            this.notification.add(_tFe("Reception: settings saved.", "Recepción: ajustes guardados."), { type: "success" });
            await this._cargarPanelRecepcion();
        } catch (e) {
            console.error("AE360 FE: error guardando panel de recepción", e);
            this.notification.add(_tFe("Could not save reception settings.", "No se pudo guardar la configuración de recepción."), { type: "danger" });
        } finally {
            this.state.panelRecepcionGuardando = false;
        }
    }

    irASeccionRecepcionAuto() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(
                _tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."),
                { type: "warning" },
            );
            return;
        }
        this.state.pestanaPrincipal = "recepcion_auto";
    }

    activarPestana(nombre) {
        if (this.interfazFeCatalogosRestringida() && nombre !== "panel") {
            this.notification.add(
                _tFe("Complete the FE catalogs initialization (wizard in the AE360 FE menu).", "Complete la inicialización de catálogos FE (asistente en el menú AE360 FE)."),
                { type: "warning" },
            );
            return;
        }
        this.state.pestanaPrincipal = nombre;
        if (nombre === "consecutivos") {
            void this.cargarConsecutivosDashboard();
        }
    }

    async cargarConsecutivosDashboard() {
        if (!this.state.puedeConfiguracionFe) {
            return;
        }
        this.state.consecutivosCargando = true;
        try {
            const data = await this.orm.call(
                "ae360.fe.config.panel",
                "obtener_consecutivos_dashboard",
                []
            );
            this._aplicarDatosConsecutivos(data, { resetArbol: true });
        } catch (e) {
            console.error("AE360 FE: consecutivos", e);
            this.state.consecutivosFilas = [];
            this.notification.add(
                _tFe(
                    "Could not load FE sequences.",
                    "No se pudieron cargar los consecutivos FE."
                ),
                { type: "danger" }
            );
        } finally {
            this.state.consecutivosCargando = false;
        }
    }

    _aplicarDatosConsecutivos(data, opciones = {}) {
        const filas = (data?.filas || []).map((fila) => ({
            ...fila,
            number_next_original: fila.number_next,
        }));
        this.state.consecutivosFilas = filas;
        this.state.consecutivosSucursales = data?.sucursales || [];
        this.state.consecutivosCajas = data?.cajas || [];
        if (opciones.resetArbol) {
            this.state.consecutivosArbolSucursales = {};
            this.state.consecutivosArbolCajas = {};
        }
        if (this.state.panelConfig) {
            this.state.panelConfig.lista_sucursales_fe = data?.sucursales || [];
            this.state.panelConfig.lista_cajas_fe = data?.cajas || [];
            if (data?.default_sucursal_id) {
                this.state.panelConfig.l10n_cr_fe_sucursal_id = data.default_sucursal_id;
            }
            if (data?.default_caja_id) {
                this.state.panelConfig.l10n_cr_fe_caja_id = data.default_caja_id;
            }
        }
    }

    _mensajeErrorFe(error, respaldo) {
        return error?.data?.message || error?.message || respaldo;
    }

    _previewConsecutivo(fila) {
        const suc = String(parseInt(fila.sucursal_numero, 10) || 0).padStart(3, "0");
        const caja = String(parseInt(fila.caja_numero, 10) || 0).padStart(5, "0");
        const tipo = String(fila.tipo || "00").padStart(2, "0").slice(-2);
        const n = String(Math.max(1, parseInt(fila.number_next, 10) || 1)).padStart(10, "0");
        return {
            consecutivo_visual: `${suc}-${caja}-${tipo}-${n}`,
        };
    }

    alCambiarProximoConsecutivo(seq, ev) {
        const n = parseInt(ev.target.value, 10);
        seq.number_next = Number.isFinite(n) && n > 0 ? n : 1;
        const preview = this._previewConsecutivo(seq);
        seq.consecutivo_visual = preview.consecutivo_visual;
    }

    cajasDeSucursalConsecutivos(sucursalId) {
        const idSucursal = Number(sucursalId);
        return (this.state.consecutivosCajas || []).filter(
            (caja) => Number(caja.sucursal_id) === idSucursal,
        );
    }

    filasDeCajaConsecutivos(cajaId) {
        const idCaja = Number(cajaId);
        return (this.state.consecutivosFilas || []).filter(
            (fila) => Number(fila.caja_id) === idCaja,
        );
    }

    estaSucursalArbolExpandida(sucursalId) {
        return Boolean(this.state.consecutivosArbolSucursales[String(sucursalId)]);
    }

    estaCajaArbolExpandida(cajaId) {
        return Boolean(this.state.consecutivosArbolCajas[String(cajaId)]);
    }

    alternarArbolSucursal(sucursalId) {
        const clave = String(sucursalId);
        this.state.consecutivosArbolSucursales = {
            ...this.state.consecutivosArbolSucursales,
            [clave]: !this.state.consecutivosArbolSucursales[clave],
        };
    }

    alternarArbolCaja(cajaId) {
        const clave = String(cajaId);
        this.state.consecutivosArbolCajas = {
            ...this.state.consecutivosArbolCajas,
            [clave]: !this.state.consecutivosArbolCajas[clave],
        };
    }

    _estadoModalConsecutivo(extra = {}) {
        return {
            visible: true,
            tipo: "sucursal",
            modo: "crear",
            sucursal_id: false,
            caja_id: false,
            nombre: "",
            numero: 1,
            guardando: false,
            ...extra,
        };
    }

    abrirModalSucursal() {
        this.state.modalConsecutivo = this._estadoModalConsecutivo({
            tipo: "sucursal",
            modo: "crear",
            nombre: "",
            numero: (this.state.consecutivosSucursales || []).length + 1,
        });
    }

    abrirModalEditarSucursal(sucursal) {
        this.state.modalConsecutivo = this._estadoModalConsecutivo({
            tipo: "sucursal",
            modo: "editar",
            sucursal_id: sucursal.id,
            nombre: sucursal.name || "",
            numero: sucursal.numero || 1,
        });
    }

    abrirModalCaja(sucursalId) {
        const cajas = this.cajasDeSucursalConsecutivos(sucursalId);
        this.state.modalConsecutivo = this._estadoModalConsecutivo({
            tipo: "caja",
            modo: "crear",
            sucursal_id: sucursalId || false,
            nombre: "",
            numero: cajas.length + 1,
        });
    }

    abrirModalEditarCaja(caja) {
        this.state.modalConsecutivo = this._estadoModalConsecutivo({
            tipo: "caja",
            modo: "editar",
            sucursal_id: caja.sucursal_id,
            caja_id: caja.id,
            nombre: caja.name || "",
            numero: caja.numero || 1,
        });
    }

    cerrarModalConsecutivo() {
        if (this.state.modalConsecutivo.guardando) {
            return;
        }
        this.state.modalConsecutivo.visible = false;
    }

    alCambiarModalConsecutivoNombre(ev) {
        this.state.modalConsecutivo.nombre = ev.target.value;
    }

    alCambiarModalConsecutivoNumero(ev) {
        const n = parseInt(ev.target.value, 10);
        this.state.modalConsecutivo.numero = Number.isFinite(n) ? n : 1;
    }

    alCambiarModalConsecutivoSucursal(ev) {
        const n = parseInt(ev.target.value, 10);
        this.state.modalConsecutivo.sucursal_id = Number.isFinite(n) ? n : false;
    }

    async confirmarModalConsecutivo() {
        const modal = this.state.modalConsecutivo;
        if (modal.guardando) {
            return;
        }
        modal.guardando = true;
        try {
            let data;
            if (modal.tipo === "sucursal" && modal.modo === "editar") {
                data = await this.orm.call("ae360.fe.config.panel", "guardar_sucursal_dashboard", [
                    modal.sucursal_id,
                    modal.nombre,
                    modal.numero,
                ]);
            } else if (modal.tipo === "caja" && modal.modo === "editar") {
                data = await this.orm.call("ae360.fe.config.panel", "guardar_caja_dashboard", [
                    modal.caja_id,
                    modal.nombre,
                    modal.numero,
                ]);
            } else if (modal.tipo === "sucursal") {
                data = await this.orm.call("ae360.fe.config.panel", "crear_sucursal_dashboard", [
                    modal.nombre,
                    modal.numero,
                ]);
            } else {
                data = await this.orm.call("ae360.fe.config.panel", "crear_caja_dashboard", [
                    modal.sucursal_id,
                    modal.nombre,
                    modal.numero,
                ]);
            }
            this._aplicarDatosConsecutivos(data);
            modal.visible = false;
            const editando = modal.modo === "editar";
            this.notification.add(
                modal.tipo === "sucursal"
                    ? (editando
                        ? _tFe("Branch updated.", "Sucursal actualizada.")
                        : _tFe("Branch created.", "Sucursal creada."))
                    : (editando
                        ? _tFe("Cash register updated.", "Caja actualizada.")
                        : _tFe("Cash register created.", "Caja creada.")),
                { type: "success" },
            );
        } catch (e) {
            console.error("AE360 FE: crear sucursal/caja", e);
            this.notification.add(
                this._mensajeErrorFe(
                    e,
                    _tFe("Could not create the record.", "No se pudo crear el registro."),
                ),
                { type: "danger" },
            );
        } finally {
            modal.guardando = false;
        }
    }

    async guardarConsecutivoFila(seq) {
        const siguiente = parseInt(seq.number_next, 10);
        if (!Number.isFinite(siguiente) || siguiente < 1) {
            this.notification.add(
                _tFe("The next number must be at least 1.", "El próximo número debe ser al menos 1."),
                { type: "warning" },
            );
            return;
        }
        if (siguiente < (seq.number_next_original || 1)) {
            const aceptar = window.confirm(
                _tFe(
                    "You are lowering the next consecutive number. That can duplicate a number already sent to Hacienda. Continue?",
                    "Está bajando el próximo consecutivo. Eso puede duplicar un número ya enviado a Hacienda. ¿Continuar?",
                ),
            );
            if (!aceptar) {
                return;
            }
        }
        this.state.consecutivosGuardandoId = seq.id;
        try {
            const data = await this.orm.call("ae360.fe.config.panel", "guardar_consecutivo_dashboard", [
                seq.id,
                siguiente,
            ]);
            this._aplicarDatosConsecutivos(data);
            this.notification.add(
                _tFe("Consecutive updated.", "Consecutivo actualizado."),
                { type: "success" },
            );
        } catch (e) {
            console.error("AE360 FE: guardar consecutivo", e);
            this.notification.add(
                this._mensajeErrorFe(
                    e,
                    _tFe("Could not save the consecutive.", "No se pudo guardar el consecutivo."),
                ),
                { type: "danger" },
            );
        } finally {
            this.state.consecutivosGuardandoId = false;
        }
    }

    async archivarSucursalConsecutivos(sucursalId) {
        try {
            const data = await this.orm.call("ae360.fe.config.panel", "archivar_sucursal_dashboard", [
                sucursalId,
            ]);
            this._aplicarDatosConsecutivos(data);
            this.notification.add(_tFe("Branch archived.", "Sucursal archivada."), { type: "success" });
        } catch (e) {
            console.error("AE360 FE: archivar sucursal", e);
            this.notification.add(
                this._mensajeErrorFe(
                    e,
                    _tFe("Could not archive the branch.", "No se pudo archivar la sucursal."),
                ),
                { type: "danger" },
            );
        }
    }

    async archivarCajaConsecutivos(cajaId) {
        try {
            const data = await this.orm.call("ae360.fe.config.panel", "archivar_caja_dashboard", [cajaId]);
            this._aplicarDatosConsecutivos(data);
            this.notification.add(_tFe("Cash register archived.", "Caja archivada."), { type: "success" });
        } catch (e) {
            console.error("AE360 FE: archivar caja", e);
            this.notification.add(
                this._mensajeErrorFe(
                    e,
                    _tFe("Could not archive the cash register.", "No se pudo archivar la caja."),
                ),
                { type: "danger" },
            );
        }
    }

    async marcarDefaultSucursalConsecutivos(sucursalId) {
        try {
            const data = await this.orm.call(
                "ae360.fe.config.panel",
                "marcar_default_sucursal_caja_dashboard",
                [sucursalId, null],
            );
            this._aplicarDatosConsecutivos(data);
            this.notification.add(
                _tFe("Default branch updated.", "Sucursal predeterminada actualizada."),
                { type: "success" },
            );
        } catch (e) {
            console.error("AE360 FE: default sucursal", e);
            this.notification.add(
                this._mensajeErrorFe(
                    e,
                    _tFe("Could not update the default branch.", "No se pudo actualizar la sucursal predeterminada."),
                ),
                { type: "danger" },
            );
        }
    }

    async marcarDefaultCajaConsecutivos(cajaId) {
        try {
            const data = await this.orm.call(
                "ae360.fe.config.panel",
                "marcar_default_sucursal_caja_dashboard",
                [null, cajaId],
            );
            this._aplicarDatosConsecutivos(data);
            this.notification.add(
                _tFe("Default cash register updated.", "Caja predeterminada actualizada."),
                { type: "success" },
            );
        } catch (e) {
            console.error("AE360 FE: default caja", e);
            this.notification.add(
                this._mensajeErrorFe(
                    e,
                    _tFe("Could not update the default cash register.", "No se pudo actualizar la caja predeterminada."),
                ),
                { type: "danger" },
            );
        }
    }

    esPestanaActiva(nombre) {
        return this.state.pestanaPrincipal === nombre;
    }

    activarPestanaReception(nombre) {
        this.state.pestanaReceptionActiva = nombre;
    }

    esPestanaReceptionActiva(nombre) {
        return this.state.pestanaReceptionActiva === nombre;
    }

    alCambiarRecepcionAutoHabilitado(ev) {
        this.state.panelRecepcion.l10n_ae360_fe_reception_auto_enabled = ev.target.checked;
    }

    alCambiarRecepcionPolitica(ev) {
        this.state.panelRecepcion.l10n_ae360_fe_reception_auto_default_policy = ev.target.value;
    }

    alCambiarRecepcionSoloMapeados(ev) {
        this.state.panelRecepcion.l10n_ae360_fe_reception_auto_only_mapped_partner = ev.target.checked;
    }

    alCambiarRecepcionMontoMax(ev) {
        const parsed = parseFloat(ev.target.value);
        this.state.panelRecepcion.l10n_ae360_fe_reception_auto_max_amount_crc = Number.isFinite(parsed)
            ? parsed
            : 0;
    }

    alCambiarRecepcionMotivoAceptacion(ev) {
        this.state.panelRecepcion.l10n_ae360_fe_reception_auto_reason_accept = ev.target.value;
    }

    alCambiarRecepcionMotivoParcial(ev) {
        this.state.panelRecepcion.l10n_ae360_fe_reception_auto_reason_partial = ev.target.value;
    }

    alCambiarRecepcionMotivoRechazo(ev) {
        this.state.panelRecepcion.l10n_ae360_fe_reception_auto_reason_reject = ev.target.value;
    }

    async _cargarPanelConfig() {
        if (!this.state.puedeConfiguracionFe) {
            this.state.panelConfigCargado = true;
            return;
        }
        try {
            const datos = await this.orm.call("ae360.fe.config.panel", "obtener_valores_panel", []);
            Object.assign(this.state.panelConfig, datos);
            // El servidor nunca devuelve el PIN; vaciar para no dejar un valor obsoleto en memoria.
            this.state.panelConfig.l10n_cr_fe_pin_certificado = "";
        } catch (e) {
            console.error("AE360 FE: error cargando configuración del panel", e);
            this.notification.add(
                _tFe("Could not load the FE panel configuration.", "No se pudo cargar la configuración FE del panel."),
                { type: "danger" },
            );
        } finally {
            this.state.panelConfigCargado = true;
        }
    }

    _payloadEmisorParaGuardar() {
        const p = this.state.panelConfig;
        const salida = {
            country_id: p.country_id || false,
            l10n_cr_fe_cedula_tipo: p.l10n_cr_fe_cedula_tipo || "02",
            vat: (p.vat || "").trim(),
            l10n_cr_fe_actividad_id: p.l10n_cr_fe_actividad_id || false,
            l10n_cr_fe_actividad: (p.l10n_cr_fe_actividad || "").trim(),
            l10n_cr_fe_sucursal_id: p.l10n_cr_fe_sucursal_id || false,
            l10n_cr_fe_caja_id: p.l10n_cr_fe_caja_id || false,
            l10n_cr_ubicacion_provincia_id: p.l10n_cr_ubicacion_provincia_id || false,
            l10n_cr_ubicacion_canton_id: p.l10n_cr_ubicacion_canton_id || false,
            l10n_cr_ubicacion_distrito_id: p.l10n_cr_ubicacion_distrito_id || false,
            l10n_cr_barrio_id: p.l10n_cr_barrio_id || false,
            l10n_cr_provincia: (p.l10n_cr_provincia || "").trim() || "1",
            l10n_cr_canton: (p.l10n_cr_canton || "").trim() || "01",
            l10n_cr_distrito: (p.l10n_cr_distrito || "").trim() || "01",
            l10n_cr_barrio: (p.l10n_cr_barrio || "").trim(),
            l10n_cr_fe_timeout: parseInt(p.l10n_cr_fe_timeout, 10) || 10,
            l10n_cr_fe_max_reintentos: parseInt(p.l10n_cr_fe_max_reintentos, 10) || 3,
            l10n_cr_fe_validar_xml_xsd: Boolean(p.l10n_cr_fe_validar_xml_xsd),
        };
        if (this.state.esAdministrador) {
            const situacionGlobal = (p.l10n_cr_fe_situacion_comprobante_global || "").trim();
            salida.l10n_cr_fe_situacion_comprobante_global = ["", "1", "2", "3"].includes(situacionGlobal)
                ? situacionGlobal
                : "";
            if (p.l10n_cr_fe_certificado_limpiar) {
                salida.l10n_cr_fe_certificado_limpiar = true;
            }
            const b64 = (p.l10n_cr_fe_certificado_base64 || "").trim();
            if (b64) {
                salida.l10n_cr_fe_certificado_base64 = b64;
            }
            salida.l10n_cr_fe_certificado_fname = (p.l10n_cr_fe_certificado_fname || "").trim();
            const pin = (p.l10n_cr_fe_pin_certificado || "").trim();
            if (pin) {
                salida.l10n_cr_fe_pin_certificado = pin;
            }
        }
        return salida;
    }

    _esErrorConexionRpc(error) {
        const nombre = error?.name || error?.exceptionName || "";
        const mensaje = String(error?.message || error?.data?.message || "");
        return (
            nombre.includes("ConnectionLost") ||
            mensaje.includes("ConnectionLost") ||
            mensaje.includes("couldn't be established") ||
            mensaje.includes("was interrupted") ||
            mensaje.includes("Failed to fetch") ||
            mensaje.includes("NetworkError")
        );
    }

    async _ormCallConReintento(modelo, metodo, args = [], kwargs = {}, intentos = 2) {
        let ultimoError;
        for (let i = 0; i < intentos; i++) {
            try {
                return await this.orm.call(modelo, metodo, args, kwargs);
            } catch (error) {
                ultimoError = error;
                if (i < intentos - 1 && this._esErrorConexionRpc(error)) {
                    await new Promise((resolve) => setTimeout(resolve, 700 * (i + 1)));
                    continue;
                }
                throw error;
            }
        }
        throw ultimoError;
    }

    _mensajeErrorGuardarEmisor(error) {
        if (this._esErrorConexionRpc(error)) {
            return _tFe(
                "The connection was interrupted while saving the issuer (often when uploading a .p12). Wait a moment and try again; if it persists, validate the certificate first and then save without re-selecting the file.",
                "Se interrumpió la conexión al guardar el emisor (suele pasar al subir un .p12). Espere un momento e intente de nuevo; si persiste, valide el certificado primero y luego guarde sin volver a elegir el archivo."
            );
        }
        return (
            error?.data?.message ||
            error?.message ||
            _tFe("Could not save the issuer configuration.", "No se pudo guardar la configuración del emisor.")
        );
    }

    async guardarPanelEmisor() {
        if (!this.state.puedeConfiguracionFe) {
            return;
        }
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(_tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."), { type: "warning" });
            return;
        }
        this.state.panelConfigGuardando = true;
        const payload = this._payloadEmisorParaGuardar();
        const enviabaCertificado = Boolean((payload.l10n_cr_fe_certificado_base64 || "").trim());
        try {
            await this._ormCallConReintento(
                "ae360.fe.config.panel",
                "guardar_valores_panel",
                [payload]
            );
            this.notification.add(_tFe("Issuer data saved.", "Datos del emisor guardados."), { type: "success" });
            this.state.panelConfig.l10n_cr_fe_certificado_base64 = "";
            this.state.panelConfig.l10n_cr_fe_certificado_limpiar = false;
        } catch (e) {
            console.error("AE360 FE: error guardando emisor", e);
            this.notification.add(this._mensajeErrorGuardarEmisor(e), { type: "danger" });
            return;
        } finally {
            this.state.panelConfigGuardando = false;
        }
        try {
            await this._cargarPanelConfig();
            if (
                this.state.esAdministrador &&
                this.state.panelConfig.l10n_cr_fe_certificado_registrado &&
                !enviabaCertificado
            ) {
                await this.validarCertificadoP12Panel(undefined, { preferStoredPin: true });
            }
        } catch (e) {
            console.error("AE360 FE: error recargando panel tras guardar emisor", e);
            this.notification.add(
                _tFe(
                    "Issuer saved, but the panel could not be refreshed. Reload the page.",
                    "El emisor se guardó, pero no se pudo refrescar el panel. Recargue la página."
                ),
                { type: "warning" }
            );
        }
    }

    async ejecutarPruebaConexionFe(opciones = {}) {
        if (!this.state.puedeConfiguracionFe) {
            return;
        }
        const abrirModal = opciones.abrirModal === true;
        try {
            const r = await this.orm.call("ae360.fe.config.panel", "ejecutar_prueba_conexion_fe", []);
            const htmlPasos = (r?.html_waf_pasos || []).filter((p) => (p?.html || "").trim());
            this.state.pruebaHaciendaResultado = r;
            this.state.pruebaHaciendaWafHtml = htmlPasos;
            this.state.pruebaHaciendaWafIndice = 0;
            this.state.modalPruebaConexionVisible = abrirModal;
            const tipo = this._tipoNotificacionPruebaHacienda(r);
            this.notification.add(
                _tFe(
                    "Connection test finished — see the detailed result.",
                    "Prueba de conexión finalizada — consulte el resultado detallado.",
                ),
                {
                    type: tipo,
                },
            );
            if (htmlPasos.length) {
                this.abrirModalHtmlWafPrueba(0);
            } else {
                this.state.modalHtmlWafVisible = false;
            }
        } catch (e) {
            const msg = e?.data?.message || e?.message || String(e);
            this.notification.add(msg, { type: "warning" });
        }
    }

    cerrarModalPruebaConexion() {
        this.state.modalPruebaConexionVisible = false;
    }

    abrirModalPruebaConexionResultado() {
        if (this.state.pruebaHaciendaResultado) {
            this.state.modalPruebaConexionVisible = true;
        }
    }

    _tipoNotificacionPruebaHacienda(r) {
        if (!r) {
            return "danger";
        }
        if (r.ok) {
            return "success";
        }
        if (r.oauth_token_ok) {
            return "success";
        }
        if (r.bloqueo_red) {
            return "warning";
        }
        return "danger";
    }

    etiquetaAmbienteHacienda(ambiente) {
        const mapa = {
            staging: _tFe("Staging (sandbox)", "Pruebas (sandbox)"),
            produccion: _tFe("Production", "Producción"),
        };
        return mapa[ambiente] || ambiente || "—";
    }

    tituloModalPruebaConexionHacienda() {
        return _tFe(
            "Connection test result — Hacienda",
            "Resultado — prueba de conexión con Hacienda",
        );
    }

    etiquetaModalPruebaAmbiente() {
        return _tFe("Environment", "Ambiente");
    }

    etiquetaModalPruebaTokenOAuth() {
        return _tFe("OAuth2 token", "Token OAuth2");
    }

    etiquetaModalPruebaBloqueoWaf() {
        return _tFe("WAF/HTML block", "Bloqueo WAF/HTML");
    }

    etiquetaModalPruebaBloqueoWafSospechado() {
        return _tFe("Suspected", "Sospechado");
    }

    etiquetaModalPruebaConectividadRecepcion() {
        return _tFe("Reception connectivity", "Conectividad recepción");
    }

    textoModalPruebaHttpMenor500() {
        return _tFe(
            "HTTP < 500 (does not prove credentials by itself)",
            "HTTP < 500 (no prueba credenciales por sí solo)",
        );
    }

    etiquetaModalPasosPrueba() {
        return _tFe("Test steps", "Pasos de la prueba");
    }

    etiquetaModalColumnaPaso() {
        return _tFe("Step", "Paso");
    }

    etiquetaModalColumnaEstado() {
        return _tFe("Status", "Estado");
    }

    etiquetaModalColumnaDetalle() {
        return _tFe("Detail", "Detalle");
    }

    textoModalBloqueoRedHtml() {
        return _tFe(
            "Network/HTML block (not a Hacienda JSON error).",
            "Bloqueo de red/HTML (no es error JSON de Hacienda).",
        );
    }

    etiquetaModalVerHtmlWaf() {
        return _tFe("View WAF HTML", "Ver HTML del WAF");
    }

    etiquetaModalCerrar() {
        return _tFe("Close", "Cerrar");
    }

    resumenTextoPruebaHacienda(r) {
        if (!r) {
            return "";
        }
        const codigos = {
            ok_all: _tFe(
                "All checks passed: OAuth2 token received and reception / invoices probes behaved as expected.",
                "Todas las comprobaciones pasaron: se obtuvo el token OAuth2 y las pruebas de recepción y comprobantes se comportaron como se esperaba.",
            ),
            oauth_ok_waf: _tFe(
                "OAuth2 token was obtained (ATV password accepted by the IdP), but one or more API steps returned an HTML page (WAF/proxy), not JSON from Hacienda.",
                "Se obtuvo el token OAuth2 (contraseña ATV aceptada por el IdP), pero uno o más pasos de la API devolvieron una página HTML (WAF/proxy), no JSON de Hacienda.",
            ),
            oauth_ok_partial: _tFe(
                "OAuth2 token was obtained (ATV password accepted by the IdP). One or more later probes failed; see the steps below.",
                "Se obtuvo el token OAuth2 (contraseña ATV aceptada por el IdP). Falló una o más pruebas posteriores; revise los pasos siguientes.",
            ),
            waf_no_cookie: _tFe(
                "Network block suspected: the response looks like HTML (WAF, proxy, or firewall), not JSON from Hacienda. If OAuth works from this server but API steps fail, paste the Cookie header from your browser into «Cookie WAF» on the Credentials tab and retry.",
                "Se sospecha bloqueo de red: la respuesta parece HTML (WAF, proxy o firewall), no JSON de Hacienda. Si OAuth funciona desde este servidor pero fallan los pasos de API, pegue el encabezado Cookie del navegador en «Cookie WAF» (Credenciales) y vuelva a probar.",
            ),
            waf_cookie_expired: _tFe(
                "Network block suspected: HTML response even with a configured WAF cookie. The cookie may have expired — copy a fresh Cookie header from the browser, save credentials, and retry.",
                "Se sospecha bloqueo de red: respuesta HTML aunque hay cookie WAF configurada. La cookie pudo caducar: copie un encabezado Cookie nuevo del navegador, guarde credenciales y vuelva a probar.",
            ),
            recep_no_oauth: _tFe(
                "The reception host returned HTTP < 500 (some connectivity), but no OAuth2 token was issued. Verify ATV user/password and that the environment matches the account.",
                "El host de recepción respondió con HTTP < 500 (hay algo de conectividad), pero no se emitió token OAuth2. Verifique usuario/contraseña ATV y que el ambiente coincida con la cuenta.",
            ),
            missing_credentials: _tFe(
                "Configure ATV username and password before running this test (administrator must save the ATV password).",
                "Configure usuario y contraseña ATV antes de ejecutar la prueba (el administrador debe guardar la contraseña ATV).",
            ),
            failed_generic: _tFe(
                "One or more checks failed; see the steps below for HTTP status and details.",
                "Una o más comprobaciones fallaron; revise los pasos siguientes para el estado HTTP y el detalle.",
            ),
        };
        return codigos[r.resumen_codigo] || codigos.failed_generic;
    }

    hintTextoPruebaHacienda(r) {
        if (!r?.hint_codigo) {
            return "";
        }
        const codigos = {
            waf_cookie_missing: _tFe(
                "Paste the full Cookie header from your browser (DevTools → Network) into «Cookie WAF» on the Credentials tab, save, and retry.",
                "Pegue el encabezado Cookie completo del navegador (Herramientas de desarrollo → Red) en «Cookie WAF» (Credenciales), guarde y vuelva a probar.",
            ),
            waf_cookie_expired: _tFe(
                "The saved WAF cookie may have expired. Open Hacienda/ATV in the browser, copy a fresh Cookie header, save credentials, and retry.",
                "La cookie WAF guardada pudo caducar. Abra Hacienda/ATV en el navegador, copie un encabezado Cookie nuevo, guarde credenciales y vuelva a probar.",
            ),
        };
        return codigos[r.hint_codigo] || "";
    }

    tituloPasoPruebaHacienda(key) {
        const codigos = {
            oauth_token: _tFe(
                "OAuth2 access token (password grant)",
                "Token de acceso OAuth2 (grant password)",
            ),
            recepcion_post_sin_bearer: _tFe(
                "Reception API — POST without Bearer (connectivity)",
                "API recepción — POST sin Bearer (conectividad)",
            ),
            recepcion_post_con_bearer: _tFe(
                "Reception API — POST with Bearer",
                "API recepción — POST con Bearer",
            ),
            comprobantes_get_bearer: _tFe(
                "Invoices API — GET with Bearer",
                "API comprobantes — GET con Bearer",
            ),
        };
        return codigos[key] || key || "—";
    }

    detallePasoPruebaHacienda(paso) {
        if (!paso) {
            return "";
        }
        const codigos = {
            atv_session_ok: _tFe("ATV session obtained (token).", "Sesión ATV obtenida (token)."),
            html_waf_block: _tFe(
                "HTML response (possible firewall, proxy, or WAF block). Not a normal JSON error from Hacienda.",
                "Respuesta HTML (posible firewall, proxy o bloqueo WAF). No es un error JSON normal de Hacienda.",
            ),
            api_error: _tFe("API or network error (see detail).", "Error de API o red (ver detalle)."),
        };
        if (paso.detalle_codigo && codigos[paso.detalle_codigo]) {
            return codigos[paso.detalle_codigo];
        }
        return paso.detalle || "";
    }

    etiquetaEstadoPasoPrueba(exito) {
        return exito ? _tFe("Passed", "Correcto") : _tFe("Failed", "Falló");
    }

    claseBadgeEstadoPasoPrueba(exito) {
        return exito ? "text-bg-success" : "text-bg-danger";
    }

    claseAlertaPruebaConexion(r) {
        if (!r) {
            return "alert-secondary";
        }
        if (r.ok) {
            return "alert-success";
        }
        if (r.oauth_token_ok && !r.bloqueo_red) {
            return "alert-warning";
        }
        if (r.oauth_token_ok) {
            return "alert-warning";
        }
        if (r.bloqueo_red) {
            return "alert-warning";
        }
        return "alert-danger";
    }

    etiquetaOpcionPasoWaf(paso, indice) {
        const titulo = this.tituloPasoPruebaHacienda(paso?.key);
        return `${indice + 1}. ${titulo} (HTTP ${paso?.http ?? "—"})`;
    }

    etiquetaSiNo(valor) {
        return valor ? _tFe("Yes", "Sí") : _tFe("No", "No");
    }

    pasoHtmlWafActual() {
        const pasos = this.state.pruebaHaciendaWafHtml || [];
        if (!pasos.length) {
            return null;
        }
        const idx = Math.min(
            Math.max(0, this.state.pruebaHaciendaWafIndice || 0),
            pasos.length - 1,
        );
        return pasos[idx];
    }

    abrirModalHtmlWafPrueba(indice = 0) {
        if (!(this.state.pruebaHaciendaWafHtml || []).length) {
            return;
        }
        this.state.pruebaHaciendaWafIndice = indice;
        this.state.pruebaHaciendaVistaHtmlModo = "preview";
        this.state.modalHtmlWafVisible = true;
    }

    abrirModalHtmlWafDesdePaso(paso) {
        const pasos = this.state.pruebaHaciendaWafHtml || [];
        const key = paso?.key;
        let indice = pasos.findIndex((p) => p.key === key);
        if (indice < 0) {
            indice = 0;
        }
        this.abrirModalHtmlWafPrueba(indice);
    }

    cerrarModalHtmlWafPrueba() {
        this.state.modalHtmlWafVisible = false;
    }

    alCambiarPasoHtmlWaf(ev) {
        const idx = parseInt(ev.target.value, 10);
        this.state.pruebaHaciendaWafIndice = Number.isFinite(idx) ? idx : 0;
    }

    alternarVistaHtmlWaf(modo) {
        this.state.pruebaHaciendaVistaHtmlModo = modo === "source" ? "source" : "preview";
    }

    alCambiarEmisorPais(ev) {
        const v = parseInt(ev.target.value, 10);
        this.state.panelConfig.country_id = Number.isFinite(v) ? v : false;
    }

    alCambiarEmisorCedulaTipo(ev) {
        this.state.panelConfig.l10n_cr_fe_cedula_tipo = ev.target.value;
    }

    alCambiarEmisorVat(ev) {
        this.state.panelConfig.vat = ev.target.value;
    }

    alCambiarEmisorSucursalId(ev) {
        const n = parseInt(ev.target.value, 10);
        this.state.panelConfig.l10n_cr_fe_sucursal_id = Number.isFinite(n) ? n : false;
        const cajas = this.cajasEmisorFiltradas();
        const cajaActual = this.state.panelConfig.l10n_cr_fe_caja_id;
        if (!cajas.some((caja) => caja.id === cajaActual)) {
            this.state.panelConfig.l10n_cr_fe_caja_id = cajas[0]?.id || false;
        }
    }

    alCambiarEmisorCajaId(ev) {
        const n = parseInt(ev.target.value, 10);
        this.state.panelConfig.l10n_cr_fe_caja_id = Number.isFinite(n) ? n : false;
    }

    cajasEmisorFiltradas() {
        const sucursalId = this.state.panelConfig.l10n_cr_fe_sucursal_id;
        const cajas = this.state.panelConfig.lista_cajas_fe || [];
        if (!sucursalId) {
            return cajas;
        }
        return cajas.filter((caja) => Number(caja.sucursal_id) === Number(sucursalId));
    }

    alCambiarEmisorSituacionGlobal(ev) {
        const valor = String(ev.target.value || "").trim();
        this.state.panelConfig.l10n_cr_fe_situacion_comprobante_global = ["", "1", "2", "3"].includes(valor)
            ? valor
            : "";
    }

    alCambiarEmisorTimeout(ev) {
        const n = parseInt(ev.target.value, 10);
        this.state.panelConfig.l10n_cr_fe_timeout = Number.isFinite(n) ? n : 10;
    }

    alCambiarEmisorReintentos(ev) {
        const n = parseInt(ev.target.value, 10);
        this.state.panelConfig.l10n_cr_fe_max_reintentos = Number.isFinite(n) ? n : 3;
    }

    alCambiarEmisorValidarXsd(ev) {
        this.state.panelConfig.l10n_cr_fe_validar_xml_xsd = ev.target.checked;
    }

    alCambiarEmisorLimpiarCert(ev) {
        this.state.panelConfig.l10n_cr_fe_certificado_limpiar = ev.target.checked;
    }

    alCambiarEmisorNombreCert(ev) {
        this.state.panelConfig.l10n_cr_fe_certificado_fname = ev.target.value;
    }

    alCambiarEmisorPinCert(ev) {
        this.state.panelConfig.l10n_cr_fe_pin_certificado = ev.target.value;
    }

    /**
     * Estado del .p12 en servidor (el &lt;input type="file"&gt; del navegador no puede mostrar
     * el nombre remoto; siempre dirá «ningún archivo seleccionado» hasta que elija uno nuevo).
     */
    etiquetaArchivoP12EnServidor() {
        const fname = (this.state.panelConfig.l10n_cr_fe_certificado_fname || "").trim();
        if (!this.state.panelConfig?.l10n_cr_fe_certificado_registrado) {
            if (fname) {
                return _tFe(
                    "Reference name «%s» is saved but the certificate binary is missing on the server. Upload the .p12 again and click «Save issuer».",
                    "Hay nombre de referencia «%s» pero falta el binario del certificado en el servidor. Vuelva a subir el .p12 y pulse «Guardar emisor».",
                ).replace("%s", fname);
            }
            return _tFe(
                "No certificate is stored on the server. Choose a .p12 file and click «Save issuer».",
                "No hay certificado guardado en el servidor. Elija un archivo .p12 y pulse «Guardar emisor».",
            );
        }
        const tam = Number(this.state.panelConfig.l10n_cr_fe_certificado_tamano_bytes) || 0;
        const tamKb = tam > 0 ? ` (${Math.round(tam / 102.4) / 10} KB)` : "";
        if (fname) {
            return _tFe(
                "Certificate on server: %s%size. The file selector above only shows a newly chosen file, not the stored one.",
                "Certificado en servidor: %s%size. El selector de archivo de arriba solo muestra un archivo recién elegido, no el guardado.",
            )
                .replace("%s", fname)
                .replace("%size", tamKb);
        }
        return _tFe(
            "A certificate binary is stored on the server (reference filename is empty).",
            "Hay un certificado guardado en el servidor (falta el nombre de referencia).",
        );
    }

    claseTextoArchivoP12EnServidor() {
        const fname = (this.state.panelConfig.l10n_cr_fe_certificado_fname || "").trim();
        if (!this.state.panelConfig?.l10n_cr_fe_certificado_registrado) {
            return fname ? "text-danger" : "text-muted";
        }
        const insp = this.state.ultimaInspeccionCertificadoDatos;
        if (insp && !insp.ok) {
            return "text-warning";
        }
        return "text-success";
    }

    _esFalloPinOCertificadoPkcs12(mensaje) {
        const s = String(mensaje || "").toLowerCase();
        return (
            s.includes("pkcs12") ||
            s.includes("deserialize") ||
            s.includes("invalid password") ||
            s.includes("contraseña") ||
            s.includes("pin")
        );
    }

    async _inspeccionarCertificadoP12Rpc(pinTemporal) {
        const b64 = (this.state.panelConfig.l10n_cr_fe_certificado_base64 || "").trim();
        const pinArg = pinTemporal === null || pinTemporal === undefined ? false : pinTemporal;
        const args = b64 ? [pinArg, b64] : [pinArg];
        return this.orm.call(
            "ae360.fe.config.panel",
            "inspeccionar_certificado_p12_con_pin",
            args,
        );
    }

    /**
     * Valida el .p12 (servidor o archivo pendiente en el formulario).
     * Con el botón «Validar certificado» se prioriza el PIN guardado en la compañía.
     * @param {string|null|undefined} [pinExplicito]
     * @param {{ preferStoredPin?: boolean }} [opciones]
     */
    async validarCertificadoP12Panel(pinExplicito, opciones = {}) {
        if (!this.state.esAdministrador) {
            return;
        }
        const pinForm = (this.state.panelConfig.l10n_cr_fe_pin_certificado || "").trim();
        const hayPinGuardado = Boolean(this.state.panelConfig.hay_pin_certificado_guardada);
        const preferStoredPin = Boolean(opciones.preferStoredPin);
        const pinCampo =
            pinExplicito !== undefined && pinExplicito !== null
                ? String(pinExplicito).trim()
                : pinForm;

        const intentosPin = [];
        if (preferStoredPin && hayPinGuardado) {
            intentosPin.push(false);
            if (pinCampo) {
                intentosPin.push(pinCampo);
            }
        } else if (pinCampo) {
            intentosPin.push(pinCampo);
            if (hayPinGuardado && pinCampo !== false) {
                intentosPin.push(false);
            }
        } else {
            intentosPin.push(false);
        }

        this.state.procesandoInspeccionCertificado = true;
        this.state.ultimaInspeccionCertificadoDatos = null;
        try {
            let resultado = { ok: false, mensaje: "" };
            let retriedWithStoredPin = false;
            for (let i = 0; i < intentosPin.length; i++) {
                const pinArg = intentosPin[i];
                resultado = await this._inspeccionarCertificadoP12Rpc(pinArg);
                if (resultado.ok) {
                    if (i > 0 && pinArg === false) {
                        retriedWithStoredPin = true;
                    }
                    break;
                }
                if (i < intentosPin.length - 1 && this._esFalloPinOCertificadoPkcs12(resultado.mensaje)) {
                    if (pinArg !== false) {
                        retriedWithStoredPin = true;
                    }
                    continue;
                }
                break;
            }
            if (resultado.ok && retriedWithStoredPin) {
                this.state.panelConfig.l10n_cr_fe_pin_certificado = "";
            }
            if (resultado.ok) {
                this.state.ultimaInspeccionCertificadoDatos = resultado;
                this.notification.add(
                    _tFe("Certificate validated successfully.", "Certificado validado correctamente."),
                    { type: "success" }
                );
            } else {
                const mensaje =
                    resultado.mensaje ||
                    _tFe("Could not read the certificate.", "No se pudo leer el certificado.");
                this.state.ultimaInspeccionCertificadoDatos = { ok: false, mensaje };
                this.notification.add(mensaje, { type: "danger" });
            }
        } catch (e) {
            console.error("AE360 FE: inspección certificado", e);
            let texto;
            if (this._esErrorConexionRpc(e)) {
                texto = _tFe(
                    "The connection was interrupted while validating the certificate. Check the PIN and try again (do not leave this page while validating).",
                    "Se interrumpió la conexión al validar el certificado. Verifique el PIN e intente de nuevo (no cambie de pestaña mientras valida)."
                );
            } else {
                texto = String(
                    e?.data?.message ||
                        e?.message ||
                        (typeof e?.data?.arguments?.[0] === "string" ? e.data.arguments[0] : "") ||
                        _tFe("Error validating certificate.", "Error al validar el certificado.")
                );
            }
            this.state.ultimaInspeccionCertificadoDatos = { ok: false, mensaje: texto };
            this.notification.add(texto, { type: "danger" });
        } finally {
            this.state.procesandoInspeccionCertificado = false;
        }
    }

    alSeleccionarCertificadoP12(ev) {
        const archivo = ev.target.files && ev.target.files[0];
        ev.target.value = "";
        if (!archivo || !this.state.esAdministrador) {
            return;
        }
        const reader = new FileReader();
        reader.onload = () => {
            const res = String(reader.result || "");
            const idx = res.indexOf("base64,");
            this.state.panelConfig.l10n_cr_fe_certificado_base64 =
                idx >= 0 ? res.slice(idx + 7) : res;
            if (!this.state.panelConfig.l10n_cr_fe_certificado_fname) {
                this.state.panelConfig.l10n_cr_fe_certificado_fname = archivo.name || "";
            }
            const pinForm = (this.state.panelConfig.l10n_cr_fe_pin_certificado || "").trim();
            if (pinForm) {
                void this.validarCertificadoP12Panel(pinForm);
            }
        };
        reader.readAsDataURL(archivo);
    }

    _valoresPanelParaGuardar() {
        const panel = this.state.panelConfig;
        const salida = {
            l10n_cr_fe_habilitado: Boolean(panel.l10n_cr_fe_habilitado),
            l10n_cr_fe_ambiente: panel.l10n_cr_fe_ambiente || "staging",
            l10n_cr_fe_usuario_atv: (panel.l10n_cr_fe_usuario_atv || "").trim(),
        };
        if (this.state.esAdministrador) {
            salida.l10n_cr_fe_contrasena_atv = panel.l10n_cr_fe_contrasena_atv ?? "";
            salida.l10n_cr_fe_waf_cookie = (panel.l10n_cr_fe_waf_cookie || "").trim();
        }
        if (panel.muestra_catalogos_admin) {
            salida.ae360_fe_cabys_source_url = panel.ae360_fe_cabys_source_url ?? "";
            salida.ae360_fe_ubicacion_cr_codificacion_url =
                panel.ae360_fe_ubicacion_cr_codificacion_url ?? "";
            salida.ae360_fe_ubicacion_cr_sync_timeout = panel.ae360_fe_ubicacion_cr_sync_timeout;
            salida.ae360_fe_ubicacion_cr_sync_enabled = Boolean(panel.ae360_fe_ubicacion_cr_sync_enabled);
            salida.ae360_fe_ciiu_correspondencia_url = panel.ae360_fe_ciiu_correspondencia_url ?? "";
        }
        return salida;
    }

    async guardarPanelConfig() {
        if (!this.state.puedeConfiguracionFe) {
            return;
        }
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(_tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."), { type: "warning" });
            return;
        }
        this.state.panelConfigGuardando = true;
        try {
            await this.orm.call("ae360.fe.config.panel", "guardar_valores_panel", [
                this._valoresPanelParaGuardar(),
            ]);
            this.notification.add(_tFe("Configuration saved.", "Configuración guardada."), { type: "success" });
            await this._cargarPanelConfig();
        } catch (e) {
            console.error("AE360 FE: error guardando configuración del panel", e);
            this.notification.add(_tFe("Could not save the configuration.", "No se pudo guardar la configuración."), { type: "danger" });
        } finally {
            this.state.panelConfigGuardando = false;
        }
    }

    irASeccionConfigFe() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(
                _tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."),
                { type: "warning" },
            );
            return;
        }
        this.state.pestanaPrincipal = "config_fe";
    }

    alCambiarPanelHabilitado(ev) {
        this.state.panelConfig.l10n_cr_fe_habilitado = ev.target.checked;
    }

    alCambiarPanelAmbiente(ev) {
        this.state.panelConfig.l10n_cr_fe_ambiente = ev.target.value;
    }

    alCambiarPanelUsuarioAtv(ev) {
        this.state.panelConfig.l10n_cr_fe_usuario_atv = ev.target.value;
    }

    alCambiarPanelContrasenaAtv(ev) {
        this.state.panelConfig.l10n_cr_fe_contrasena_atv = ev.target.value;
    }

    alCambiarPanelWafCookie(ev) {
        this.state.panelConfig.l10n_cr_fe_waf_cookie = ev.target.value;
    }

    async guardarPanelCredenciales() {
        await this.guardarPanelConfig();
    }

    irASeccionEmisorFe() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(
                _tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."),
                { type: "warning" },
            );
            return;
        }
        this.state.pestanaPrincipal = "emisor_fe";
    }

    alCambiarPanelUrlCabys(ev) {
        this.state.panelConfig.ae360_fe_cabys_source_url = ev.target.value;
    }

    alCambiarPanelUrlUbicacion(ev) {
        this.state.panelConfig.ae360_fe_ubicacion_cr_codificacion_url = ev.target.value;
    }

    alCambiarPanelUrlCiiu(ev) {
        this.state.panelConfig.ae360_fe_ciiu_correspondencia_url = ev.target.value;
    }

    alCambiarPanelTimeoutUbicacion(ev) {
        const parsed = parseInt(ev.target.value, 10);
        this.state.panelConfig.ae360_fe_ubicacion_cr_sync_timeout = Number.isFinite(parsed)
            ? parsed
            : 120;
    }

    alCambiarPanelSyncUbicacion(ev) {
        this.state.panelConfig.ae360_fe_ubicacion_cr_sync_enabled = ev.target.checked;
    }

    async _cargarDatos({ silent } = {}) {
        try {
            const [
                kpis,
                ultimosEnviados,
                ultimosRecibidos,
                estadoHacienda,
                erroresPayload,
                estadoColas,
            ] = await Promise.all([
                this._cargarKPIs(),
                this._cargarUltimosEnviados(),
                this._cargarUltimosRecibidos(),
                this.orm.call("ae360.fe.config.panel", "obtener_estado_hacienda_dashboard", []),
                this.orm.call("ae360.fe.config.panel", "obtener_errores_dashboard", []),
                this.orm.call("ae360.fe.config.panel", "obtener_colas_dashboard", []),
            ]);
            this.state.kpis = kpis;
            this.state.ultimosEnviados = ultimosEnviados;
            this.state.ultimosRecibidos = ultimosRecibidos;
            this.state.estadoHacienda = estadoHacienda || {
                entornos: [],
                fuente: "",
                url_documentacion: "",
                texto_aviso: "",
                credenciales_atv_configuradas: false,
            };
            this.state.erroresFrecuentes = erroresPayload?.filas || erroresPayload || [];
            this.state.erroresResumen = erroresPayload?.resumen || [];
            if (estadoColas && typeof estadoColas === "object") {
                const cron = estadoColas.cron_emision || {};
                this.state.estadoColas = {
                    pendiente: estadoColas.pendiente || 0,
                    en_cola: estadoColas.en_cola || 0,
                    enviado: estadoColas.enviado || 0,
                    procesando: estadoColas.procesando || 0,
                    contingencia: estadoColas.contingencia || 0,
                    error: estadoColas.error || 0,
                    items: estadoColas.items || [],
                    cronEmision: {
                        activo: !!cron.activo,
                        intervaloTexto: cron.intervalo_texto || "",
                        proximaEjecucion: cron.proxima_ejecucion || "",
                    },
                };
            }
            this.state.alertas = this._calcularAlertas(kpis);
        } catch (e) {
            console.error("AE360 FE Dashboard: error cargando datos", e);
            if (!silent) {
                this.notification.add(
                    _tFe("Could not load FE panel data. Please try again.", "No se pudieron cargar los datos del panel FE. Intente de nuevo."),
                    { type: "danger" },
                );
            }
        } finally {
            this.state.loading = false;
        }
    }

    async _cargarKPIs() {
        const desde = this.state.fechaDesde || fechaLocalIso();
        const hasta = this.state.fechaHasta || desde;
        return this.orm.call("ae360.fe.config.panel", "obtener_kpis_dashboard_fecha", [desde, hasta]);
    }

    async _cargarUltimosEnviados() {
        const desde = this.state.fechaDesde || fechaLocalIso();
        const hasta = this.state.fechaHasta || desde;
        const payload = await this.orm.call(
            "ae360.fe.config.panel",
            "obtener_registro_envios_dashboard",
            [desde, hasta, 300]
        );
        this.state.ultimosEnviadosNota = "";
        return payload.items || [];
    }

    async _cargarUltimosRecibidos() {
        const desde = this.state.fechaDesde || fechaLocalIso();
        const hasta = this.state.fechaHasta || desde;
        if (!this.state.recepcionInstalado) {
            return [];
        }
        const payload = await this.orm.call(
            "ae360.fe.config.panel",
            "obtener_registro_recepciones_dashboard",
            [desde, hasta, 300]
        );
        return payload.items || [];
    }

    _calcularAlertas(kpis) {
        const alertas = [];
        if (kpis.contingencia > 0) {
            alertas.push({
                tipo: "warning",
                mensaje: `${kpis.contingencia} documento(s) en contingencia pendientes de reenvío.`,
                accion: "fe_contingencia",
            });
        }
        if (kpis.rechazadas > 0) {
            alertas.push({
                tipo: "danger",
                mensaje: `${kpis.rechazadas} factura(s) rechazada(s) requieren corrección.`,
                accion: "fe_rechazadas",
            });
        }
        if ((kpis.error || 0) > 0) {
            alertas.push({
                tipo: "danger",
                mensaje: `${kpis.error} documento(s) con error técnico.`,
                accion: "fe_error",
            });
        }
        return alertas;
    }

    /** Número de versión instalada del módulo, o vacío si aún no hay dato. */
    etiquetaVersionPie() {
        return (this.state.versionModulo || "").trim();
    }

    alCambiarFechaDashboardDesde(ev) {
        const valor = ev.target.value;
        if (!valor) {
            return;
        }
        this.state.fechaDesde = valor;
    }

    alCambiarFechaDashboardHasta(ev) {
        const valor = ev.target.value;
        if (!valor) {
            return;
        }
        this.state.fechaHasta = valor;
    }

    alPulsarTeclaFechaDashboard(ev) {
        if (ev.key !== "Enter") {
            return;
        }
        ev.preventDefault();
        this.buscarPorFechasDashboard();
    }

    buscarPorFechasDashboard() {
        const desde = this.state.fechaDesde || fechaLocalIso();
        const hasta = this.state.fechaHasta || desde;
        if (hasta < desde) {
            this.state.fechaDesde = hasta;
            this.state.fechaHasta = desde;
        } else {
            this.state.fechaDesde = desde;
            this.state.fechaHasta = hasta;
        }
        this.state.loading = true;
        this._cargarDatos({ silent: false });
    }

    abrirInstaladorComponentes() {
        this.action.doAction("ae360.action_ae360_installer");
    }

    abrirAlertaDashboard(alerta) {
        const pestana = alerta?.accion === "fe_contingencia" ? "colas" : "errores";
        this.activarPestana(pestana);
    }

    abrirFacturas() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(
                _tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."),
                { type: "warning" },
            );
            return;
        }
        this.action.doAction("ae360_fe.action_fe_facturas");
    }

    abrirPendientesEnvio() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(
                _tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."),
                { type: "warning" },
            );
            return;
        }
        this.action.doAction("ae360_fe.action_fe_pendientes_envio");
    }

    abrirFacturaCola(moveId) {
        if (!moveId) {
            return;
        }
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "account.move",
            res_id: moveId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    _mostrarResultadoAccionOdoo(accion) {
        if (accion && accion.type === "ir.actions.client" && accion.tag === "display_notification") {
            const params = accion.params || {};
            this.notification.add(params.message || _tFe("Operation completed.", "Operación completada."), {
                title: params.title,
                type: params.type || "success",
                sticky: !!params.sticky,
            });
        }
    }

    async enviarDocumentoCola(moveId, moveName = "") {
        await this.abrirModalEmision(moveId, moveName);
    }

    cerrarModalEmision() {
        if (this.state.modalEmision.cargando) {
            return;
        }
        this.state.modalEmision = estadoInicialModalEmision();
    }

    modalEmisionCambiarPestana(pestana) {
        this.state.modalEmision.pestana = pestana;
    }

    iconoPasoEmision(estado) {
        const map = {
            ok: "fa fa-check-circle text-success",
            error: "fa fa-times-circle text-danger",
            running: "fa fa-spinner fa-spin text-primary",
            pending: "fa fa-circle-o text-muted",
        };
        return map[estado] || map.pending;
    }

    copiarDesdeTextarea(ev) {
        const grupo = ev?.currentTarget?.closest?.(".input-group");
        const textarea = grupo?.querySelector?.("textarea");
        const contenido = textarea?.value ?? textarea?.textContent ?? "";
        return this.copiarTextoPortapapeles(contenido);
    }

    _copiarTextoFallback(contenido) {
        const ta = document.createElement("textarea");
        ta.value = contenido;
        ta.setAttribute("readonly", "readonly");
        ta.style.position = "fixed";
        ta.style.left = "-9999px";
        ta.style.top = "0";
        document.body.appendChild(ta);
        ta.focus();
        ta.select();
        let ok = false;
        try {
            ok = document.execCommand("copy");
        } catch (e) {
            console.warn("AE360 FE: execCommand copy", e);
        }
        document.body.removeChild(ta);
        return ok;
    }

    async copiarTextoPortapapeles(texto) {
        const contenido = (texto || "").toString();
        if (!contenido) {
            return;
        }
        if (navigator.clipboard?.writeText) {
            try {
                await navigator.clipboard.writeText(contenido);
                this.notification.add(_tFe("Copied to clipboard.", "Copiado al portapapeles."), { type: "success" });
                return;
            } catch (e) {
                console.warn("AE360 FE: clipboard API", e);
            }
        }
        if (this._copiarTextoFallback(contenido)) {
            this.notification.add(_tFe("Copied to clipboard.", "Copiado al portapapeles."), { type: "success" });
        } else {
            this.notification.add(_tFe("Could not copy. Select the text manually.", "No se pudo copiar. Seleccione el texto manualmente."), {
                type: "warning",
            });
        }
    }

    _onEscapeModales(ev) {
        if (ev.key !== "Escape") {
            return;
        }
        if (this.state.modalConsecutivo?.visible && !this.state.modalConsecutivo.guardando) {
            ev.preventDefault();
            this.cerrarModalConsecutivo();
            return;
        }
        if (this.state.modalDocumentos?.abierto) {
            ev.preventDefault();
            this.cerrarModalDocumentos();
            return;
        }
        if (this.state.modalEmision?.abierto && !this.state.modalEmision.cargando) {
            ev.preventDefault();
            this.cerrarModalEmision();
            return;
        }
        if (this.state.modalHtmlWafVisible) {
            ev.preventDefault();
            this.cerrarModalHtmlWafPrueba();
            return;
        }
        if (this.state.modalPruebaConexionVisible) {
            ev.preventDefault();
            this.cerrarModalPruebaConexion();
        }
    }

    cerrarModalDocumentos() {
        this.state.modalDocumentos = estadoInicialModalDocumentos();
    }

    modalDocumentosCambiarPestana(pestana) {
        this.state.modalDocumentos.pestana = pestana;
    }

    _aplicarDatosRespuestaHaciendaEnEstado(estadoDestino, datos) {
        const payload = datos || {};
        const filas = Array.isArray(payload.filas) ? payload.filas : [];
        const textoRespuesta = (payload.texto_respuesta || "").trim();
        const textoFormateado = (payload.texto_respuesta_formateado || textoRespuesta).trim();
        estadoDestino.respuestaResumen = filas;
        estadoDestino.tieneRespuestaResumen = filas.length > 0;
        estadoDestino.xmlRespuesta = textoRespuesta;
        estadoDestino.xmlRespuestaFormateado = textoFormateado || textoRespuesta;
        estadoDestino.tieneXmlRespuesta = !!textoRespuesta;
        estadoDestino.tieneRespuestaHacienda =
            estadoDestino.tieneXmlRespuesta || estadoDestino.tieneRespuestaResumen;
    }

    async _cargarRespuestaHaciendaEnEstado(estadoDestino, moveId) {
        try {
            const datos = await this.orm.call(
                "account.move",
                "l10n_cr_fe_datos_respuesta_hacienda_panel",
                [[moveId]],
            );
            this._aplicarDatosRespuestaHaciendaEnEstado(estadoDestino, datos);
        } catch (e) {
            console.warn("AE360 FE: datos respuesta Hacienda", e);
            estadoDestino.respuestaResumen = [];
            estadoDestino.tieneRespuestaResumen = false;
            estadoDestino.tieneRespuestaHacienda = false;
        }
    }


    async _cargarArtefactosFeEnModal(estadoDestino, moveId) {
        const filas = await this.orm.read("account.move", [moveId], [
            "l10n_cr_fe_pdf_factura_electronica",
            "l10n_cr_fe_pdf_factura_electronica_nombre",
            "l10n_cr_fe_xml_envio",
            "l10n_cr_fe_consecutivo",
            "l10n_cr_fe_clave",
        ]);
        const move = filas[0] || {};
        const pdfB64 = (move.l10n_cr_fe_pdf_factura_electronica || "").trim();
        const xmlEnvio = (move.l10n_cr_fe_xml_envio || "").trim();
        let xmlEnvioFmt = xmlEnvio;
        try {
            if (xmlEnvio) {
                xmlEnvioFmt = await this.orm.call("account.move", "l10n_cr_fe_formatear_xml", [xmlEnvio]);
            }
        } catch (e) {
            console.warn("AE360 FE: formateo XML envío en servidor", e);
            xmlEnvioFmt = formatearXmlLegible(xmlEnvio);
        }
        if (xmlEnvio && !xmlEnvioFmt.includes("\n")) {
            xmlEnvioFmt = formatearXmlLegible(xmlEnvio);
        }
        await this._cargarRespuestaHaciendaEnEstado(estadoDestino, moveId);
        const tituloFe = (move.l10n_cr_fe_consecutivo || "").trim();
        estadoDestino.cargando = false;
        estadoDestino.tienePdf = !!pdfB64;
        estadoDestino.pdfDataUrl = pdfB64 ? `data:application/pdf;base64,${pdfB64}` : "";
        estadoDestino.xmlEnvio = xmlEnvio;
        estadoDestino.xmlEnvioFormateado = xmlEnvioFmt || xmlEnvio;
        estadoDestino.tieneXmlEnvio = !!xmlEnvio;
        if (tituloFe) {
            estadoDestino.moveNameFe = tituloFe;
        }
        return move;
    }

    async abrirModalDocumentosEnviados(moveId, moveName = "", pestanaInicial = "pdf") {
        if (!moveId) {
            return;
        }
        const pestana = ["pdf", "xml_envio", "respuesta_hacienda"].includes(pestanaInicial)
            ? pestanaInicial === "respuesta_resumen"
                ? "respuesta_hacienda"
                : pestanaInicial
            : "pdf";
        this.state.modalDocumentos = {
            ...estadoInicialModalDocumentos(),
            abierto: true,
            moveId,
            moveName: moveName || `#${moveId}`,
            cargando: true,
            pestana,
        };
        try {
            await this._cargarArtefactosFeEnModal(this.state.modalDocumentos, moveId);
            const xmlEnvio = this.state.modalDocumentos.xmlEnvio;
            const pdfB64 = this.state.modalDocumentos.tienePdf;
            const tieneRespuesta = this.state.modalDocumentos.tieneRespuestaHacienda;
            if (pestana === "pdf" && !pdfB64 && xmlEnvio) {
                this.state.modalDocumentos.pestana = "xml_envio";
            } else if (pestana === "pdf" && !pdfB64 && tieneRespuesta) {
                this.state.modalDocumentos.pestana = "respuesta_hacienda";
            } else if (pestana === "xml_envio" && !xmlEnvio && tieneRespuesta) {
                this.state.modalDocumentos.pestana = "respuesta_hacienda";
            } else if (pestana === "respuesta_hacienda" && !tieneRespuesta && xmlEnvio) {
                this.state.modalDocumentos.pestana = "xml_envio";
            }
            const activa2 = this.state.modalDocumentos.pestana;
            const vacio =
                (activa2 === "pdf" && !pdfB64) ||
                (activa2 === "xml_envio" && !xmlEnvio) ||
                (activa2 === "respuesta_hacienda" && !tieneRespuesta);
            if (vacio) {
                this.state.modalDocumentos.mensajeVacio = _tFe(
                    "No file available for this voucher.",
                    "No hay archivo disponible para este comprobante."
                );
            }
        } catch (e) {
            console.error("AE360 FE: error cargando archivos del comprobante", e);
            this.state.modalDocumentos.cargando = false;
            this.state.modalDocumentos.mensajeVacio = _tFe("Could not load the voucher files.", "No se pudieron cargar los archivos del comprobante.");
            this.notification.add(this.state.modalDocumentos.mensajeVacio, { type: "danger" });
        }
    }

    _delay(ms) {
        return new Promise((resolve) => setTimeout(resolve, ms));
    }

    async _animarPasosEmisionDesdeServidor(pasosServidor) {
        let pasos = PASOS_EMISION_PLANTILLA.map((p) => ({ ...p, state: "pending", message: "" }));
        this.state.modalEmision.pasos = pasos;
        for (const pasoSrv of pasosServidor || []) {
            const idx = pasos.findIndex((p) => p.id === pasoSrv.id);
            if (idx < 0) {
                continue;
            }
            pasos = pasos.map((p, i) =>
                i === idx ? { ...p, state: "running", message: "" } : { ...p }
            );
            this.state.modalEmision.pasos = pasos;
            await this._delay(180);
            pasos = pasos.map((p, i) => (i === idx ? { ...pasoSrv } : { ...p }));
            this.state.modalEmision.pasos = pasos;
            if (pasoSrv.state === "error") {
                break;
            }
            await this._delay(220);
        }
    }

    async abrirModalEmision(moveId, moveName = "") {
        if (!moveId || this.state.colaProcesando) {
            return;
        }
        this.state.colaProcesando = true;
        this.state.modalEmision = {
            ...estadoInicialModalEmision(),
            abierto: true,
            moveId,
            moveName: moveName || `#${moveId}`,
            cargando: true,
        };
        try {
            const resultado = await this.orm.call("account.move", "l10n_cr_fe_emitir_con_seguimiento", [
                [moveId],
            ]);
            await this._animarPasosEmisionDesdeServidor(resultado.pasos || []);
            this.state.modalEmision.terminado = true;
            this.state.modalEmision.cargando = false;
            this.state.modalEmision.exito = !!resultado.success;
            this.state.modalEmision.mensajeError = resultado.mensaje_error || "";
            const xmlEnvioRaw = resultado.xml_envio || "";
            this.state.modalEmision.xmlEnvio = xmlEnvioRaw;
            this.state.modalEmision.xmlEnvioFormateado = formatearXmlLegible(xmlEnvioRaw);
            try {
                if (xmlEnvioRaw) {
                    this.state.modalEmision.xmlEnvioFormateado = await this.orm.call(
                        "account.move",
                        "l10n_cr_fe_formatear_xml",
                        [xmlEnvioRaw]
                    );
                }
            } catch (e) {
                console.warn("AE360 FE: formateo XML emisión", e);
            }
            await this._cargarRespuestaHaciendaEnEstado(this.state.modalEmision, moveId);
            this.state.modalEmision.tienePdf = !!(resultado.pdf_base64 || "");
            this.state.modalEmision.pdfDataUrl = resultado.pdf_base64
                ? `data:application/pdf;base64,${resultado.pdf_base64}`
                : "";
            if (resultado.consecutivo) {
                this.state.modalEmision.moveName = `${moveName || ""} · ${resultado.consecutivo}`.replace(/^ · /, "");
            }
            if (resultado.success && this.state.modalEmision.tienePdf) {
                this.state.modalEmision.pestana = "pdf";
            } else if (resultado.success && this.state.modalEmision.tieneRespuestaHacienda) {
                this.state.modalEmision.pestana = "respuesta_hacienda";
            } else if (resultado.success && xmlEnvioRaw) {
                this.state.modalEmision.pestana = "xml_envio";
            }
            await this._cargarDatos({ silent: true });
        } catch (e) {
            console.error("AE360 FE Dashboard: error emisión con seguimiento", e);
            this.state.modalEmision.cargando = false;
            this.state.modalEmision.terminado = true;
            const msg =
                e?.data?.message ||
                e?.message ||
                _tFe("Could not run the send. Check the FE configuration.", "No se pudo ejecutar el envío. Revise la configuración FE.");
            this.state.modalEmision.pasos = [
                {
                    id: "error",
                    label: _tFe("Error", "Error"),
                    state: "error",
                    message: typeof msg === "string" ? msg : String(msg),
                },
            ];
            this.notification.add(_tFe("Error sending to Hacienda.", "Error al enviar a Hacienda."), { type: "danger" });
        } finally {
            this.state.colaProcesando = false;
        }
    }

    async devolverDocumentoACola(moveId) {
        if (!moveId || this.state.colaProcesando) {
            return;
        }
        this.state.colaProcesando = true;
        try {
            const accion = await this.orm.call("account.move", "action_l10n_cr_fe_devolver_a_cola", [[moveId]]);
            this._mostrarResultadoAccionOdoo(accion);
            await this._cargarDatos({ silent: true });
        } catch (e) {
            console.error("AE360 FE Dashboard: error devolviendo documento a cola", e);
            this.notification.add(_tFe("Could not return the document to the queue.", "No se pudo devolver el documento a la cola."), { type: "danger" });
        } finally {
            this.state.colaProcesando = false;
        }
    }

    async procesarColaPendientesAhora() {
        if (this.state.colaProcesando) {
            return;
        }
        this.state.colaProcesando = true;
        try {
            const accion = await this.orm.call(
                "ae360.fe.config.panel",
                "procesar_cola_pendientes_dashboard",
                [],
            );
            this._mostrarResultadoAccionOdoo(accion);
            await this._cargarDatos({ silent: true });
        } catch (e) {
            console.error("AE360 FE Dashboard: error procesando cola pendientes", e);
            this.notification.add(
                _tFe("Could not process the pending queue.", "No se pudo procesar la cola de pendientes."),
                { type: "danger" },
            );
        } finally {
            this.state.colaProcesando = false;
        }
    }

    /**
     * Abre catálogos desde la pestaña «Catálogos FE» con acción en línea (nombre visible en breadcrumb)
     * y sin depender de xmlids en ir.model.data hasta que se actualice el módulo en la base.
     */
    abrirVentanaCatalogoFe(clave) {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(_tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."), { type: "warning" });
            return;
        }
        const ventanas = {
            cabys: {
                type: "ir.actions.act_window",
                name: "Catálogo CABYS",
                res_model: "l10n_cr.cabys.catalog",
                view_mode: "list,form",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
                target: "current",
            },
            forma_farmaceutica: {
                type: "ir.actions.act_window",
                name: "Formas farmacéuticas FE",
                res_model: "l10n_cr.forma.farmaceutica",
                view_mode: "list,form",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
                target: "current",
            },
            unidad_medida_fe: {
                type: "ir.actions.act_window",
                name: "Unidades de medida FE (Nota 15)",
                res_model: "l10n_cr.unidad_medida_fe",
                view_mode: "list,form",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
                target: "current",
            },
            tipo_codigo_comercial_fe: {
                type: "ir.actions.act_window",
                name: "Tipo código comercial FE (Nota 12)",
                res_model: "l10n_cr.tipo_codigo_comercial_fe",
                view_mode: "list,form",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
                target: "current",
            },
            tipo_transaccion_fe: {
                type: "ir.actions.act_window",
                name: "Tipos de transacción (Nota 22)",
                res_model: "l10n_cr.tipo_transaccion_fe",
                view_mode: "list,form",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
                target: "current",
            },
            tipo_documento_otros_cargos_fe: {
                type: "ir.actions.act_window",
                name: "Tipo documento otros cargos (Nota 16)",
                res_model: "l10n_cr.tipo_documento_otros_cargos_fe",
                view_mode: "list,form",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
                target: "current",
            },
            catalogo_codigo_fe: {
                type: "ir.actions.act_window",
                name: "Códigos catálogo FE (Hacienda)",
                res_model: "l10n_cr.codigo_catalogo_fe",
                view_mode: "list,form",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
                target: "current",
            },
            catalogo_familia_fe: {
                type: "ir.actions.act_window",
                name: "Familias catálogo FE",
                res_model: "l10n_cr.catalogo_familia_fe",
                view_mode: "list,form",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
                target: "current",
            },
            ciiu: {
                type: "ir.actions.act_window",
                name: "Correspondencia CIIU (ATV / TRIBU-CR)",
                res_model: "l10n_cr.ciiu.correspondencia",
                view_mode: "list,form",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
                target: "current",
                context: { search_default_activos: 1 },
            },
            provincia: {
                type: "ir.actions.act_window",
                name: "Provincias CR",
                res_model: "l10n_cr.ubicacion.provincia",
                view_mode: "list,form",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
                target: "current",
            },
            canton: {
                type: "ir.actions.act_window",
                name: "Cantones CR",
                res_model: "l10n_cr.ubicacion.canton",
                view_mode: "list,form",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
                target: "current",
            },
            distrito: {
                type: "ir.actions.act_window",
                name: "Distritos CR",
                res_model: "l10n_cr.ubicacion.distrito",
                view_mode: "list,form",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
                target: "current",
            },
            barrio: {
                type: "ir.actions.act_window",
                name: "Barrios CR",
                res_model: "l10n_cr.ubicacion.barrio",
                view_mode: "list,form",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
                target: "current",
            },
            impuesto: {
                type: "ir.actions.act_window",
                name: "Impuestos",
                res_model: "account.tax",
                view_mode: "list,form",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
                target: "current",
            },
            producto: {
                type: "ir.actions.act_window",
                name: "Productos",
                res_model: "product.template",
                view_mode: "list,form",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
                target: "current",
            },
            contacto: {
                type: "ir.actions.act_window",
                name: "Contactos",
                res_model: "res.partner",
                view_mode: "list,form",
                views: [
                    [false, "list"],
                    [false, "form"],
                ],
                target: "current",
            },
        };
        const accion = ventanas[clave];
        if (!accion) {
            return;
        }
        this.action.doAction(accion);
    }

    abrirCatalogoCabys() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(
                _tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."),
                { type: "warning" },
            );
            return;
        }
        this.action.doAction("ae360_fe.action_l10n_cr_cabys_catalog");
    }

    abrirUbicacionesCr() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(
                _tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."),
                { type: "warning" },
            );
            return;
        }
        this.action.doAction("ae360_fe.action_l10n_cr_ubicacion_barrio");
    }

    /**
     * call_kw exige lista de ids como primer argumento en métodos de instancia.
     * @returns {Promise<void>}
     */

    /** @returns {Promise<void>} */
    async sincronizarCorrespondenciaCiiuDesdeDashboard() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(_tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."), { type: "warning" });
            return;
        }
        if (this.state.sincronizacionCiiuEnCurso) {
            return;
        }
        this.state.sincronizacionCiiuEnCurso = true;
        try {
            const accion = await this.orm.call(
                "ae360.fe.hacienda.sync",
                "sincronizar_correspondencia_ciiu_hacienda",
                [],
            );
            if (accion && accion.type) {
                this.action.doAction(accion);
            }
            await this._cargarPanelConfig();
        } catch (error) {
            const mensaje =
                (error && error.data && error.data.message) ||
                (error && error.message) ||
                _tFe("Could not sync CIIU mapping.", "No se pudo sincronizar la correspondencia CIIU.");
            this.notification.add(String(mensaje), { type: "danger" });
        } finally {
            this.state.sincronizacionCiiuEnCurso = false;
        }
    }

    get propsEmisorCiiuMany2one() {
        const p = this.state.panelConfig;
        const id = p.l10n_cr_fe_actividad_id;
        const value =
            id && Number(id) > 0
                ? {
                      id,
                      display_name:
                          p.l10n_cr_fe_actividad_id_display_name ||
                          p.l10n_cr_fe_actividad ||
                          String(id),
                  }
                : false;
        return {
            relation: "l10n_cr.ciiu.correspondencia",
            value,
            update: (pair) => this._actualizarEmisorCiiuMany2one(pair),
            domain: () => [["active", "=", true]],
            placeholder: this.fePanelM2oStrings.search,
            string: this.fePanelM2oStrings.ciiu,
            canCreate: false,
            canCreateEdit: false,
            canQuickCreate: false,
            canOpen: false,
            context: {},
        };
    }

    get propsEmisorUbicacionProvinciaMany2one() {
        const p = this.state.panelConfig;
        const id = p.l10n_cr_ubicacion_provincia_id;
        const value =
            id && Number(id) > 0
                ? {
                      id,
                      display_name: p.l10n_cr_ubicacion_provincia_id_display_name || String(id),
                  }
                : false;
        return {
            relation: "l10n_cr.ubicacion.provincia",
            value,
            update: (pair) => this._actualizarEmisorUbicacionProvinciaMany2one(pair),
            domain: () => [],
            placeholder: this.fePanelM2oStrings.search,
            string: this.fePanelM2oStrings.provincia,
            canCreate: false,
            canCreateEdit: false,
            canQuickCreate: false,
            canOpen: false,
            context: {},
        };
    }

    get propsEmisorUbicacionCantonMany2one() {
        const p = this.state.panelConfig;
        const id = p.l10n_cr_ubicacion_canton_id;
        const value =
            id && Number(id) > 0
                ? {
                      id,
                      display_name: p.l10n_cr_ubicacion_canton_id_display_name || String(id),
                  }
                : false;
        return {
            relation: "l10n_cr.ubicacion.canton",
            value,
            update: (pair) => this._actualizarEmisorUbicacionCantonMany2one(pair),
            domain: () => {
                const provinciaId = p.l10n_cr_ubicacion_provincia_id;
                return provinciaId ? [["provincia_id", "=", provinciaId]] : [["id", "=", 0]];
            },
            placeholder: this.fePanelM2oStrings.search,
            string: this.fePanelM2oStrings.canton,
            canCreate: false,
            canCreateEdit: false,
            canQuickCreate: false,
            canOpen: false,
            context: {},
        };
    }

    get propsEmisorUbicacionDistritoMany2one() {
        const p = this.state.panelConfig;
        const id = p.l10n_cr_ubicacion_distrito_id;
        const value =
            id && Number(id) > 0
                ? {
                      id,
                      display_name: p.l10n_cr_ubicacion_distrito_id_display_name || String(id),
                  }
                : false;
        return {
            relation: "l10n_cr.ubicacion.distrito",
            value,
            update: (pair) => this._actualizarEmisorUbicacionDistritoMany2one(pair),
            domain: () => {
                const cantonId = p.l10n_cr_ubicacion_canton_id;
                return cantonId ? [["canton_id", "=", cantonId]] : [["id", "=", 0]];
            },
            placeholder: this.fePanelM2oStrings.search,
            string: this.fePanelM2oStrings.distrito,
            canCreate: false,
            canCreateEdit: false,
            canQuickCreate: false,
            canOpen: false,
            context: {},
        };
    }

    get propsEmisorUbicacionBarrioMany2one() {
        const p = this.state.panelConfig;
        const id = p.l10n_cr_barrio_id;
        const value =
            id && Number(id) > 0
                ? {
                      id,
                      display_name: p.l10n_cr_barrio_id_display_name || String(id),
                  }
                : false;
        return {
            relation: "l10n_cr.ubicacion.barrio",
            value,
            update: (pair) => this._actualizarEmisorUbicacionBarrioMany2one(pair),
            domain: () => {
                const distritoId = p.l10n_cr_ubicacion_distrito_id;
                return distritoId ? [["distrito_id", "=", distritoId]] : [["id", "=", 0]];
            },
            placeholder: this.fePanelM2oStrings.search,
            string: this.fePanelM2oStrings.barrio,
            canCreate: false,
            canCreateEdit: false,
            canQuickCreate: false,
            canOpen: false,
            context: {},
        };
    }

    async _sincronizarCodigosXmlUbicacionEmisor() {
        const p = this.state.panelConfig;
        let pr = "1";
        let ca = "01";
        let di = "01";
        let ba = "";
        try {
            if (p.l10n_cr_ubicacion_provincia_id) {
                const r = await this.orm.read("l10n_cr.ubicacion.provincia", [p.l10n_cr_ubicacion_provincia_id], [
                    "codigo",
                ]);
                if (r[0] && r[0].codigo) {
                    pr = String(r[0].codigo).trim() || "1";
                }
            }
            if (p.l10n_cr_ubicacion_canton_id) {
                const r = await this.orm.read("l10n_cr.ubicacion.canton", [p.l10n_cr_ubicacion_canton_id], ["codigo"]);
                if (r[0] && r[0].codigo) {
                    ca = String(r[0].codigo).trim() || "01";
                }
            }
            if (p.l10n_cr_ubicacion_distrito_id) {
                const r = await this.orm.read("l10n_cr.ubicacion.distrito", [p.l10n_cr_ubicacion_distrito_id], [
                    "codigo",
                ]);
                if (r[0] && r[0].codigo) {
                    di = String(r[0].codigo).trim() || "01";
                }
            }
            if (p.l10n_cr_barrio_id) {
                const r = await this.orm.read("l10n_cr.ubicacion.barrio", [p.l10n_cr_barrio_id], ["codigo"]);
                if (r[0] && r[0].codigo) {
                    ba = String(r[0].codigo).trim();
                }
            }
        } catch (e) {
            console.debug("AE360 FE: sync códigos XML ubicación", e);
        }
        p.l10n_cr_provincia = pr;
        p.l10n_cr_canton = ca;
        p.l10n_cr_distrito = di;
        p.l10n_cr_barrio = ba;
    }

    async _actualizarEmisorCiiuMany2one(pair) {
        const p = this.state.panelConfig;
        if (!pair || !pair.id) {
            p.l10n_cr_fe_actividad_id = false;
            p.l10n_cr_fe_actividad_id_display_name = false;
            p.l10n_cr_fe_actividad = "";
            return;
        }
        p.l10n_cr_fe_actividad_id = pair.id;
        p.l10n_cr_fe_actividad_id_display_name = pair.display_name || "";
        const recs = await this.orm.read("l10n_cr.ciiu.correspondencia", [pair.id], ["codigo_ciiu4"]);
        p.l10n_cr_fe_actividad = (recs[0] && recs[0].codigo_ciiu4) || "";
    }

    async _actualizarEmisorUbicacionProvinciaMany2one(pair) {
        const p = this.state.panelConfig;
        if (!pair || !pair.id) {
            p.l10n_cr_ubicacion_provincia_id = false;
            p.l10n_cr_ubicacion_provincia_id_display_name = false;
        } else {
            p.l10n_cr_ubicacion_provincia_id = pair.id;
            p.l10n_cr_ubicacion_provincia_id_display_name = pair.display_name || "";
        }
        p.l10n_cr_ubicacion_canton_id = false;
        p.l10n_cr_ubicacion_canton_id_display_name = false;
        p.l10n_cr_ubicacion_distrito_id = false;
        p.l10n_cr_ubicacion_distrito_id_display_name = false;
        p.l10n_cr_barrio_id = false;
        p.l10n_cr_barrio_id_display_name = false;
        await this._sincronizarCodigosXmlUbicacionEmisor();
    }

    async _actualizarEmisorUbicacionCantonMany2one(pair) {
        const p = this.state.panelConfig;
        if (!pair || !pair.id) {
            p.l10n_cr_ubicacion_canton_id = false;
            p.l10n_cr_ubicacion_canton_id_display_name = false;
        } else {
            p.l10n_cr_ubicacion_canton_id = pair.id;
            p.l10n_cr_ubicacion_canton_id_display_name = pair.display_name || "";
        }
        p.l10n_cr_ubicacion_distrito_id = false;
        p.l10n_cr_ubicacion_distrito_id_display_name = false;
        p.l10n_cr_barrio_id = false;
        p.l10n_cr_barrio_id_display_name = false;
        await this._sincronizarCodigosXmlUbicacionEmisor();
    }

    async _actualizarEmisorUbicacionDistritoMany2one(pair) {
        const p = this.state.panelConfig;
        if (!pair || !pair.id) {
            p.l10n_cr_ubicacion_distrito_id = false;
            p.l10n_cr_ubicacion_distrito_id_display_name = false;
        } else {
            p.l10n_cr_ubicacion_distrito_id = pair.id;
            p.l10n_cr_ubicacion_distrito_id_display_name = pair.display_name || "";
        }
        p.l10n_cr_barrio_id = false;
        p.l10n_cr_barrio_id_display_name = false;
        await this._sincronizarCodigosXmlUbicacionEmisor();
    }

    async _actualizarEmisorUbicacionBarrioMany2one(pair) {
        const p = this.state.panelConfig;
        if (!pair || !pair.id) {
            p.l10n_cr_barrio_id = false;
            p.l10n_cr_barrio_id_display_name = false;
        } else {
            p.l10n_cr_barrio_id = pair.id;
            p.l10n_cr_barrio_id_display_name = pair.display_name || "";
        }
        await this._sincronizarCodigosXmlUbicacionEmisor();
    }

    async sincronizarCatalogoCabysDesdeDashboard() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(_tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."), { type: "warning" });
            return;
        }
        if (this.state.sincronizacionCabysEnCurso) {
            return;
        }
        this.state.sincronizacionCabysEnCurso = true;
        try {
            const accion = await this.orm.call("l10n_cr.cabys.catalog", "action_sync_from_source", [[]]);
            if (accion && accion.type) {
                this.action.doAction(accion);
            }
        } catch (error) {
            const mensaje =
                (error && error.data && error.data.message) ||
                (error && error.message) ||
                _tFe("Could not sync CABYS.", "No se pudo sincronizar CABYS.");
            this.notification.add(String(mensaje), { type: "danger" });
        } finally {
            this.state.sincronizacionCabysEnCurso = false;
        }
    }

    /** @returns {Promise<void>} */
    async sincronizarUbicacionesCrDesdeDashboard() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(_tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."), { type: "warning" });
            return;
        }
        if (this.state.sincronizacionUbicacionesEnCurso) {
            return;
        }
        this.state.sincronizacionUbicacionesEnCurso = true;
        try {
            const accion = await this.orm.call(
                "l10n_cr.ubicacion.barrio",
                "action_sincronizar_ubicaciones_cr",
                [[]],
            );
            if (accion && accion.type) {
                this.action.doAction(accion);
            }
        } catch (error) {
            const mensaje =
                (error && error.data && error.data.message) ||
                (error && error.message) ||
                _tFe("Could not sync locations.", "No se pudo sincronizar ubicaciones.");
            this.notification.add(String(mensaje), { type: "danger" });
        } finally {
            this.state.sincronizacionUbicacionesEnCurso = false;
        }
    }

    abrirAsistenteSincronizacionXsd() {
        this.action.doAction("ae360_fe.action_ae360_fe_sincronizacion_xsd_wizard");
    }

    abrirAsistenteSincronizacionCiiu() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(_tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."), { type: "warning" });
            return;
        }
        this.action.doAction("ae360_fe.action_ae360_fe_sincronizacion_ciiu_wizard");
    }

    abrirAsistenteSincronizacionFormaFarmaceutica() {
        this.action.doAction("ae360_fe.action_ae360_fe_sincronizacion_forma_farmaceutica_wizard");
    }

    /** @returns {Promise<void>} */
    async sincronizarXsdHaciendaDesdeDashboard() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(_tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."), { type: "warning" });
            return;
        }
        if (this.state.sincronizacionXsdHaciendaEnCurso) {
            return;
        }
        this.state.sincronizacionXsdHaciendaEnCurso = true;
        try {
            const accion = await this.orm.call("ae360.fe.hacienda.sync", "sincronizar_esquemas_xsd_v44", []);
            if (accion && accion.type) {
                this.action.doAction(accion);
            }
        } catch (error) {
            const mensaje =
                (error && error.data && error.data.message) ||
                (error && error.message) ||
                _tFe("Could not download the XSDs.", "No se pudieron descargar los XSD.");
            this.notification.add(String(mensaje), { type: "danger" });
        } finally {
            this.state.sincronizacionXsdHaciendaEnCurso = false;
        }
    }

    /** @returns {Promise<void>} */
    async sincronizarFormasFarmaceuticasDesdeDashboard() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(_tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."), { type: "warning" });
            return;
        }
        if (this.state.sincronizacionFormaFarmaEnCurso) {
            return;
        }
        this.state.sincronizacionFormaFarmaEnCurso = true;
        try {
            const accion = await this.orm.call(
                "ae360.fe.hacienda.sync",
                "sincronizar_formas_farmaceuticas_hacienda",
                [],
            );
            if (accion && accion.type) {
                this.action.doAction(accion);
            }
        } catch (error) {
            const mensaje =
                (error && error.data && error.data.message) ||
                (error && error.message) ||
                _tFe("Could not sync the pharmaceutical forms catalog.", "No se pudo sincronizar el catálogo de formas farmacéuticas.");
            this.notification.add(String(mensaje), { type: "danger" });
        } finally {
            this.state.sincronizacionFormaFarmaEnCurso = false;
        }
    }

    abrirRepararVistasCabys() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(
                _tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."),
                { type: "warning" },
            );
            return;
        }
        this.action.doAction("ae360_fe.action_reparar_vistas_lista_cabys_wizard");
    }

    abrirRecepcion() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(
                _tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."),
                { type: "warning" },
            );
            return;
        }
        this.action.doAction("ae360_fe_reception.action_fe_reception");
    }

    abrirSubirXml() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(
                _tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."),
                { type: "warning" },
            );
            return;
        }
        this.action.doAction("ae360_fe_reception.action_fe_upload_xml");
    }

    async reintentarContingencia() {
        if (this.interfazFeCatalogosRestringida()) {
            this.notification.add(_tFe("Complete the FE catalogs initialization.", "Complete la inicialización de catálogos FE."), { type: "warning" });
            return;
        }
        try {
            await this.orm.call("account.move", "action_fe_reintentar_contingencia", []);
            this.notification.add(_tFe("Contingency retry started.", "Reintento de contingencia iniciado."), { type: "success" });
            await this._cargarDatos({ silent: true });
        } catch (e) {
            console.error("AE360 FE Dashboard: error en reintento de contingencia", e);
            this.notification.add(
                _tFe("Could not start the contingency retry.", "No se pudo iniciar el reintento de contingencia."),
                { type: "danger" },
            );
        }
    }

    // ── Filtros de tablas (barra tipo buscador Odoo) ─────────────────────────

    filtroTablaBusqueda(tabla) {
        return this.state.filtrosTablas[tabla]?.busqueda || "";
    }

    filtroTablaEstado(tabla) {
        return this.state.filtrosTablas[tabla]?.estado || "";
    }

    filtroTablaExtra(tabla, campo) {
        const f = this.state.filtrosTablas[tabla];
        if (!f) {
            return "";
        }
        const valor = f[campo];
        if (Array.isArray(valor)) {
            return valor;
        }
        return valor || "";
    }

    muestraBusquedaGlobalTabla(tabla) {
        return tabla !== "enviados";
    }

    filtroTablaActivo(tabla) {
        const f = this.state.filtrosTablas[tabla];
        if (!f) {
            return false;
        }
        const barraActiva = Boolean(
            (f.busqueda || "").trim() ||
            f.estado ||
            (f.estados || []).length ||
            f.partner ||
            (f.partner_ids || []).length ||
            f.tipo ||
            (f.tipos || []).length ||
            f.canal ||
            f.operacion ||
            (f.operaciones || []).length
        );
        if (barraActiva) {
            return true;
        }
        return tabla === "enviados" && this._hayFiltrosColumnasEnviados();
    }

    opcionesFiltroEstadoTabla(tabla) {
        const valores = FILTROS_ESTADO_POR_TABLA[tabla] || [""];
        return valores.map((valor) => ({
            valor,
            etiqueta: this.etiquetaFiltroEstadoTabla(tabla, valor),
        }));
    }

    etiquetaFiltroEstadoTabla(tabla, estado) {
        const base = estado === ""
            ? _tFe("All", "Todos")
            : tabla === "hacienda"
              ? estado === "OK"
                  ? _tFe("Operational", "Operativo")
                  : _tFe("With failures", "Con fallas")
              : this.estadoLabel(estado);
        if (tabla !== "enviados") {
            return base;
        }
        const metricas = this.metricasEstadosEnviados();
        const key = estado || "__todos__";
        const metrica = metricas[key] || { cantidad: 0, monto: 0 };
        return `${base} (${metrica.cantidad} · ${this.formatMonto(metrica.monto || 0, [0, "CRC"])})`;
    }

    alCambiarFiltroTabla(tabla, ev) {
        if (!this.state.filtrosTablas[tabla]) {
            return;
        }
        this.state.filtrosTablas[tabla].busqueda = ev.target.value;
    }

    activarFiltroEstadoTabla(tabla, estado) {
        if (!this.state.filtrosTablas[tabla]) {
            return;
        }
        this.state.filtrosTablas[tabla].estado = estado;
    }

    limpiarFiltroTabla(tabla) {
        if (!this.state.filtrosTablas[tabla]) {
            return;
        }
        this.state.filtrosTablas[tabla].busqueda = "";
        this.state.filtrosTablas[tabla].estado = "";
        this.state.filtrosTablas[tabla].estados = [];
        this.state.filtrosTablas[tabla].partner = "";
        this.state.filtrosTablas[tabla].partner_ids = [];
        this.state.filtrosTablas[tabla].partner_busqueda = "";
        this.state.filtrosTablas[tabla].tipo = "";
        this.state.filtrosTablas[tabla].tipos = [];
        this.state.filtrosTablas[tabla].canal = "";
        this.state.filtrosTablas[tabla].operacion = "";
        this.state.filtrosTablas[tabla].operaciones = [];
        if (tabla === "enviados") {
            this.state.filtrosColumnasEnviados = {};
        }
    }

    cambiarFiltroExtraTabla(tabla, campo, valor) {
        if (!this.state.filtrosTablas[tabla]) {
            return;
        }
        if (!["partner", "tipo", "canal", "operacion"].includes(campo)) {
            return;
        }
        this.state.filtrosTablas[tabla][campo] = valor || "";
    }

    _alternarValorMultiFiltro(tabla, campo, valor, checked) {
        if (!this.state.filtrosTablas[tabla]) {
            return;
        }
        const v = String(valor || "").trim();
        if (!v) {
            return;
        }
        const actuales = new Set((this.state.filtrosTablas[tabla][campo] || []).map(String));
        if (checked) {
            actuales.add(v);
        } else {
            actuales.delete(v);
        }
        this.state.filtrosTablas[tabla][campo] = Array.from(actuales);
    }

    _valorMultiSeleccionado(tabla, campo, valor) {
        const seleccionados = this.state.filtrosTablas[tabla]?.[campo] || [];
        return seleccionados.includes(String(valor || ""));
    }

    alternarEstadoEnviado(valor, checked) {
        this._alternarValorMultiFiltro("enviados", "estados", valor, checked);
    }

    estadoEnviadoSeleccionado(valor) {
        return this._valorMultiSeleccionado("enviados", "estados", valor);
    }

    alternarOperacionEnviado(valor, checked) {
        this._alternarValorMultiFiltro("enviados", "operaciones", valor, checked);
    }

    operacionEnviadoSeleccionada(valor) {
        return this._valorMultiSeleccionado("enviados", "operaciones", valor);
    }

    alternarTipoEnviado(valor, checked) {
        this._alternarValorMultiFiltro("enviados", "tipos", valor, checked);
    }

    tipoEnviadoSeleccionado(valor) {
        return this._valorMultiSeleccionado("enviados", "tipos", valor);
    }

    alCambiarBusquedaPartnerTabla(tabla, ev) {
        if (!this.state.filtrosTablas[tabla]) {
            return;
        }
        this.state.filtrosTablas[tabla].partner_busqueda = ev.target.value || "";
    }

    alAlternarDropdownFiltro(ev) {
        const actual = ev.currentTarget;
        if (!actual?.open) {
            return;
        }
        const contenedor = actual.closest(".o_fe_dashboard_barra_filtros_inner") || document;
        const abiertos = contenedor.querySelectorAll("details.o_fe_filtro_multi[open], details.o_fe_filtro_partner_multi[open]");
        for (const detalle of abiertos) {
            if (detalle !== actual) {
                detalle.removeAttribute("open");
            }
        }
    }

    partnerTablaSeleccionado(tabla, partnerId) {
        const seleccionados = this.state.filtrosTablas[tabla]?.partner_ids || [];
        return seleccionados.includes(String(partnerId));
    }

    alternarFiltroPartnerTabla(tabla, partnerId, checked) {
        if (!this.state.filtrosTablas[tabla]) {
            return;
        }
        const id = String(partnerId || "");
        if (!id) {
            return;
        }
        const actuales = new Set(this.state.filtrosTablas[tabla].partner_ids || []);
        if (checked) {
            actuales.add(id);
        } else {
            actuales.delete(id);
        }
        this.state.filtrosTablas[tabla].partner_ids = Array.from(actuales);
    }

    limpiarFiltroPartnerTabla(tabla) {
        if (!this.state.filtrosTablas[tabla]) {
            return;
        }
        this.state.filtrosTablas[tabla].partner_ids = [];
    }

    etiquetaFiltroPartnersSeleccionados(tabla) {
        const seleccionados = this.state.filtrosTablas[tabla]?.partner_ids || [];
        if (!seleccionados.length) {
            return _tFe("Customer: All", "Cliente: Todos");
        }
        if (seleccionados.length === 1) {
            const opciones = this.opcionesFiltroPartnerTabla(tabla);
            const match = opciones.find((opt) => String(opt.valor) === String(seleccionados[0]));
            return match
                ? (_idiomaEsUsuario() ? `Cliente: ${match.etiqueta}` : `Customer: ${match.etiqueta}`)
                : _tFe("Customer: 1 selected", "Cliente: 1 seleccionado");
        }
        return `Cliente: ${seleccionados.length} seleccionados`;
    }

    _filtrarItemsTabla(items, filtros, camposBusquedaFn, campoEstadoFn) {
        const lista = items || [];
        if (!filtros) {
            return lista;
        }
        const busqueda = (filtros.busqueda || "").trim().toLowerCase();
        const estado = filtros.estado || "";
        return lista.filter((item) => {
            if (estado && campoEstadoFn(item) !== estado) {
                return false;
            }
            if (!busqueda) {
                return true;
            }
            const campos = camposBusquedaFn(item);
            return campos.some((c) => String(c ?? "").toLowerCase().includes(busqueda));
        });
    }

    itemsColaFiltrados() {
        return this._filtrarItemsTabla(
            this.state.estadoColas.items,
            this.state.filtrosTablas.colas,
            (item) => [item.partner, item.name, item.consecutivo, item.clave, item.mensaje],
            (item) => item.estado || "",
        );
    }

    ultimosEnviadosFiltrados() {
        const base = this._filtrarItemsTabla(
            this.state.ultimosEnviados,
            this.state.filtrosTablas.enviados,
            (item) => [
                item.partner_id?.[1],
                item.name,
                item.l10n_cr_fe_consecutivo,
                item.l10n_cr_fe_mensaje_hacienda,
                item.l10n_cr_fe_tipo_comprobante,
                item.invoice_date,
                item.l10n_cr_fe_fecha_envio,
            ],
            (item) => item.l10n_cr_fe_estado || "",
        );
        const filtros = this.state.filtrosTablas.enviados || {};
        const filtrados = base.filter((item) => {
            if (filtros.partner && String(item.partner_id?.[0] || "") !== String(filtros.partner)) {
                return false;
            }
            const partnersMulti = filtros.partner_ids || [];
            if (partnersMulti.length && !partnersMulti.includes(String(item.partner_id?.[0] || ""))) {
                return false;
            }
            const tiposMulti = filtros.tipos || [];
            if (filtros.tipo && String(item.l10n_cr_fe_tipo_comprobante || "") !== String(filtros.tipo)) {
                return false;
            }
            if (tiposMulti.length && !tiposMulti.includes(String(item.l10n_cr_fe_tipo_comprobante || ""))) {
                return false;
            }
            const estadosMulti = filtros.estados || [];
            if (estadosMulti.length && !estadosMulti.includes(String(item.l10n_cr_fe_estado || ""))) {
                return false;
            }
            if (!this._cumpleFiltroOperacionEnviados(item, filtros.operacion || "", filtros.operaciones || [])) {
                return false;
            }
            return this._cumpleFiltrosColumnasEnviados(item);
        });
        return this._ordenarEnviados(filtrados);
    }

    ultimosRecibidosFiltrados() {
        const base = this._filtrarItemsTabla(
            this.state.ultimosRecibidos,
            this.state.filtrosTablas.recibidos,
            (item) => [
                item.partner_id?.[1],
                item.name,
                item.tipo_comprobante,
                item.clave,
                item.mensaje_respuesta,
            ],
            (item) => item.estado || "",
        );
        const filtros = this.state.filtrosTablas.recibidos || {};
        return base.filter((item) => {
            if (filtros.partner && String(item.partner_id?.[0] || "") !== String(filtros.partner)) {
                return false;
            }
            if (filtros.tipo && String(item.tipo_comprobante || "") !== String(filtros.tipo)) {
                return false;
            }
            if (filtros.canal && String(item.canal_origen || "") !== String(filtros.canal)) {
                return false;
            }
            return true;
        });
    }

    opcionesFiltroPartnerTabla(tabla) {
        const items = tabla === "enviados" ? this.state.ultimosEnviados : this.state.ultimosRecibidos;
        const mapa = new Map();
        for (const it of items || []) {
            const id = it?.partner_id?.[0];
            const nombre = it?.partner_id?.[1];
            if (id && nombre && !mapa.has(String(id))) {
                mapa.set(String(id), nombre);
            }
        }
        return Array.from(mapa.entries())
            .map(([valor, etiqueta]) => ({ valor, etiqueta }))
            .sort((a, b) => a.etiqueta.localeCompare(b.etiqueta, "es"));
    }

    opcionesFiltroPartnerTablaFiltradas(tabla) {
        const busqueda = String(this.state.filtrosTablas[tabla]?.partner_busqueda || "")
            .trim()
            .toLowerCase();
        const opciones = this.opcionesFiltroPartnerTabla(tabla);
        if (!busqueda) {
            return opciones;
        }
        return opciones.filter((opt) => String(opt.etiqueta || "").toLowerCase().includes(busqueda));
    }

    opcionesFiltroTipoTabla(tabla) {
        const items = tabla === "enviados" ? this.state.ultimosEnviados : this.state.ultimosRecibidos;
        const mapa = new Map();
        for (const it of items || []) {
            const codigo = String(
                tabla === "enviados" ? (it?.l10n_cr_fe_tipo_comprobante || "") : (it?.tipo_comprobante || ""),
            ).trim();
            if (!codigo || mapa.has(codigo)) {
                continue;
            }
            const etiqueta = tabla === "enviados"
                ? (it?.l10n_cr_fe_tipo_comprobante_label || codigo)
                : codigo;
            mapa.set(codigo, etiqueta);
        }
        return Array.from(mapa.entries())
            .map(([valor, etiqueta]) => ({ valor, etiqueta }))
            .sort((a, b) => a.valor.localeCompare(b.valor, "es"));
    }

    opcionesFiltroCanalRecepcion() {
        return [
            { valor: "api", etiqueta: "API" },
            { valor: "correo", etiqueta: "Correo" },
            { valor: "manual", etiqueta: "Manual" },
        ];
    }

    _cumpleFiltroOperacionEnviados(item, operacionSimple, operacionesMulti = []) {
        const validarOperacion = (op) => {
            if (op === "enviado_ok") {
                return Boolean(item.enviado_ok);
            }
            if (op === "contiene_error") {
                return Boolean(item.contiene_error);
            }
            if (op === "error_hacienda") {
                return Boolean(item.error_hacienda);
            }
            if (op === "error_sistema") {
                return Boolean(item.error_sistema);
            }
            return true;
        };
        if (operacionSimple && !validarOperacion(operacionSimple)) {
            return false;
        }
        if (operacionesMulti.length) {
            return operacionesMulti.some((op) => validarOperacion(op));
        }
        return true;
    }

    _enviadosFiltradosSinEstado() {
        const filtros = this.state.filtrosTablas.enviados || {};
        const base = this._filtrarItemsTabla(
            this.state.ultimosEnviados,
            { ...filtros, estado: "" },
            (item) => [
                item.partner_id?.[1],
                item.name,
                item.l10n_cr_fe_consecutivo,
                item.l10n_cr_fe_mensaje_hacienda,
                item.l10n_cr_fe_tipo_comprobante,
                item.invoice_date,
                item.l10n_cr_fe_fecha_envio,
            ],
            (item) => item.l10n_cr_fe_estado || "",
        );
        return base.filter((item) => {
            if (filtros.partner && String(item.partner_id?.[0] || "") !== String(filtros.partner)) {
                return false;
            }
            const partnersMulti = filtros.partner_ids || [];
            if (partnersMulti.length && !partnersMulti.includes(String(item.partner_id?.[0] || ""))) {
                return false;
            }
            const tiposMulti = filtros.tipos || [];
            if (filtros.tipo && String(item.l10n_cr_fe_tipo_comprobante || "") !== String(filtros.tipo)) {
                return false;
            }
            if (tiposMulti.length && !tiposMulti.includes(String(item.l10n_cr_fe_tipo_comprobante || ""))) {
                return false;
            }
            return this._cumpleFiltroOperacionEnviados(item, filtros.operacion || "", filtros.operaciones || []);
        });
    }

    metricasEstadosEnviados() {
        const base = this._enviadosFiltradosSinEstado();
        const metricas = { __todos__: { cantidad: base.length, monto: 0 } };
        for (const item of base) {
            const estado = item.l10n_cr_fe_estado || "";
            const monto = Number(item.resumen_totalcomprobante || item.amount_total || 0);
            metricas.__todos__.monto += monto;
            if (!metricas[estado]) {
                metricas[estado] = { cantidad: 0, monto: 0 };
            }
            metricas[estado].cantidad += 1;
            metricas[estado].monto += monto;
        }
        return metricas;
    }

    metricasOperacionesEnviados() {
        const base = this._enviadosFiltradosSinEstado();
        const metricas = { __todos__: { cantidad: base.length, monto: 0 } };
        const claves = ["enviado_ok", "contiene_error", "error_hacienda", "error_sistema"];
        for (const clave of claves) {
            metricas[clave] = { cantidad: 0, monto: 0 };
        }
        for (const item of base) {
            const monto = Number(item.resumen_totalcomprobante || item.amount_total || 0);
            metricas.__todos__.monto += monto;
            for (const clave of claves) {
                const match = this._cumpleFiltroOperacionEnviados(item, clave, []);
                if (!match) {
                    continue;
                }
                metricas[clave].cantidad += 1;
                metricas[clave].monto += monto;
            }
        }
        return metricas;
    }

    metricasTiposEnviados() {
        const base = this._enviadosFiltradosSinEstado();
        const metricas = { __todos__: { cantidad: base.length, monto: 0 } };
        for (const item of base) {
            const tipo = String(item.l10n_cr_fe_tipo_comprobante || "").trim();
            const monto = Number(item.resumen_totalcomprobante || item.amount_total || 0);
            metricas.__todos__.monto += monto;
            if (!tipo) {
                continue;
            }
            if (!metricas[tipo]) {
                metricas[tipo] = { cantidad: 0, monto: 0 };
            }
            metricas[tipo].cantidad += 1;
            metricas[tipo].monto += monto;
        }
        return metricas;
    }

    opcionesFiltroEstadoEnviadosMulti() {
        const metricas = this.metricasEstadosEnviados();
        return (FILTROS_ESTADO_POR_TABLA.enviados || [])
            .filter((v) => v)
            .map((valor) => ({
                valor,
                etiqueta: this.estadoLabel(valor),
                docs: metricas[valor]?.cantidad || 0,
                monto: metricas[valor]?.monto || 0,
            }));
    }

    opcionesFiltroOperacionEnviadosMulti() {
        const metricas = this.metricasOperacionesEnviados();
        return [
            { valor: "enviado_ok", etiqueta: "Enviado" },
            { valor: "contiene_error", etiqueta: "Contiene error" },
            { valor: "error_hacienda", etiqueta: "Error Hacienda" },
            { valor: "error_sistema", etiqueta: "Error sistema" },
        ].map((opt) => ({
            ...opt,
            docs: metricas[opt.valor]?.cantidad || 0,
            monto: metricas[opt.valor]?.monto || 0,
        }));
    }

    opcionesFiltroTipoEnviadosMulti() {
        const metricas = this.metricasTiposEnviados();
        return this.opcionesFiltroTipoTabla("enviados").map((opt) => ({
            ...opt,
            docs: metricas[opt.valor]?.cantidad || 0,
            monto: metricas[opt.valor]?.monto || 0,
        }));
    }

    etiquetaResumenFiltroMultiEnviados(campo, titulo, totalOpciones) {
        const seleccionados = this.state.filtrosTablas.enviados?.[campo] || [];
        if (!seleccionados.length) {
            return `${titulo}: Todos`;
        }
        if (seleccionados.length === totalOpciones) {
            return `${titulo}: Todos`;
        }
        if (seleccionados.length === 1) {
            return `${titulo}: 1 seleccionado`;
        }
        return `${titulo}: ${seleccionados.length} seleccionados`;
    }

    resumenEnviadosFiltrados() {
        const items = this.ultimosEnviadosFiltrados();
        return items.reduce(
            (acc, item) => {
                acc.documentos += 1;
                acc.total_serv_gravados += Number(item.resumen_totalservgravados || 0);
                acc.total_serv_exentos += Number(item.resumen_totalservexentos || 0);
                acc.total_merc_gravadas += Number(item.resumen_totalmercanciasgravadas || 0);
                acc.total_merc_exentas += Number(item.resumen_totalmercanciasexentas || 0);
                acc.total_gravado += Number(item.resumen_totalgravado || 0);
                acc.total_exento += Number(item.resumen_totalexento || 0);
                acc.total_venta += Number(item.resumen_totalventa || 0);
                acc.total_descuentos += Number(item.resumen_totaldescuentos || 0);
                acc.total_venta_neta += Number(item.resumen_totalventaneta || 0);
                acc.total_impuesto += Number(item.resumen_totalimpuesto || 0);
                acc.total_comprobante += Number(item.resumen_totalcomprobante || item.amount_total || 0);
                return acc;
            },
            {
                documentos: 0,
                total_serv_gravados: 0,
                total_serv_exentos: 0,
                total_merc_gravadas: 0,
                total_merc_exentas: 0,
                total_gravado: 0,
                total_exento: 0,
                total_venta: 0,
                total_descuentos: 0,
                total_venta_neta: 0,
                total_impuesto: 0,
                total_comprobante: 0,
            },
        );
    }

    erroresFrecuentesFiltrados() {
        return this._filtrarItemsTabla(
            this.state.erroresFrecuentes,
            this.state.filtrosTablas.errores,
            (item) => [item.partner, item.name, item.consecutivo, item.clave, item.mensaje],
            (item) => item.estado || "",
        );
    }

    erroresResumenFiltrados() {
        return this._filtrarItemsTabla(
            this.state.erroresResumen,
            this.state.filtrosTablas.errores_resumen,
            (item) => [item.mensaje, item.estado],
            (item) => item.estado || "",
        );
    }

    entornosHaciendaFiltrados() {
        const items = this.state.estadoHacienda.entornos || [];
        const filtros = this.state.filtrosTablas.hacienda;
        const busqueda = (filtros?.busqueda || "").trim().toLowerCase();
        const estadoFiltro = filtros?.estado || "";
        return items.filter((ent) => {
            if (estadoFiltro === "OK" && ent.estado !== "OK") {
                return false;
            }
            if (estadoFiltro === "ERROR" && ent.estado === "OK") {
                return false;
            }
            if (!busqueda) {
                return true;
            }
            return [ent.nombre, ent.estado, ent.ultima_actualizacion].some((c) =>
                String(c ?? "").toLowerCase().includes(busqueda),
            );
        });
    }

    _conteoFiltradoTabla(tabla) {
        const map = {
            colas: () => this.itemsColaFiltrados().length,
            enviados: () => this.ultimosEnviadosFiltrados().length,
            recibidos: () => this.ultimosRecibidosFiltrados().length,
            errores: () => this.erroresFrecuentesFiltrados().length,
            errores_resumen: () => this.erroresResumenFiltrados().length,
            hacienda: () => this.entornosHaciendaFiltrados().length,
        };
        return map[tabla] ? map[tabla]() : 0;
    }

    mensajeConteoFiltroTabla(tabla, total) {
        if (!this.filtroTablaActivo(tabla)) {
            return "";
        }
        const filtrados = this._conteoFiltradoTabla(tabla);
        if (filtrados === total) {
            return "";
        }
        return _idiomaEsUsuario() ? `${filtrados} de ${total}` : _t("%s of %s", filtrados, total);
    }

    mensajeVacioTablaFiltrada(tabla, total, mensajeSinDatos) {
        if (total > 0 && this.filtroTablaActivo(tabla) && this._conteoFiltradoTabla(tabla) === 0) {
            return _tFe("No record matches the active filters.", "Ningún registro coincide con los filtros activos.");
        }
        return mensajeSinDatos;
    }

    estadoLabel(estado) {
        const mapa = _idiomaEsUsuario() ? ESTADO_LABELS_ES : ESTADO_LABELS_EN;
        return mapa[estado] || estado;
    }

    estadoClass(estado) {
        return ESTADO_CLASS[estado] || "badge text-bg-secondary";
    }

    _respuestaHaciendaTexto(move) {
        const mensaje = String(move?.l10n_cr_fe_mensaje_hacienda || "").trim();
        if (mensaje) {
            return mensaje;
        }
        if (move?.tiene_xml_respuesta) {
            return "Respuesta XML guardada.";
        }
        return "";
    }

    respuestaHaciendaPreview(move, maxLen = 78) {
        const texto = this._respuestaHaciendaTexto(move);
        if (!texto) {
            return "—";
        }
        if (texto.length <= maxLen) {
            return texto;
        }
        return `${texto.slice(0, maxLen - 1).trimEnd()}…`;
    }

    respuestaHaciendaLineas(move) {
        const texto = this._respuestaHaciendaTexto(move);
        if (!texto || texto === "Respuesta XML guardada.") {
            return [];
        }
        const normalizado = texto
            .replace(/\r\n?/g, "\n")
            .replace(/\t+/g, " ")
            .replace(/[ ]{2,}/g, " ")
            .trim();
        let lineas = normalizado
            .split(/\n+/)
            .map((linea) => linea.trim())
            .filter(Boolean);
        if (lineas.length <= 1) {
            lineas = normalizado
                .replace(/\.\s+/g, ".\n")
                .split(/\s*(?:\||;)\s*|\n+/)
                .map((linea) => linea.trim())
                .filter(Boolean);
        }
        if (!lineas.length) {
            return [normalizado];
        }
        return lineas.slice(0, 12);
    }

    formatMonto(amount, currency) {
        if (!currency) {
            return amount.toLocaleString("es-CR");
        }
        return new Intl.NumberFormat("es-CR", {
            style: "currency",
            currency: currency[1] || "CRC",
            minimumFractionDigits: 0,
        }).format(amount);
    }

    formatMontoSinMoneda(amount) {
        const n = Number(amount);
        if (!Number.isFinite(n)) {
            return "0,00";
        }
        return new Intl.NumberFormat("es-CR", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
        }).format(n);
    }

    columnasFiltroEnviados() {
        return COLUMNAS_FILTRO_ENVIOS;
    }

    _columnaFiltroEnviados(campo) {
        return COLUMNAS_FILTRO_ENVIOS.find((col) => col.campo === campo) || null;
    }

    _tipoFiltroColumna(colOCampo) {
        const col = typeof colOCampo === "string"
            ? this._columnaFiltroEnviados(colOCampo)
            : colOCampo;
        return col?.filtro || "text";
    }

    _operadorPorDefectoColumna(campo) {
        const tipo = this._tipoFiltroColumna(campo);
        if (tipo === "number") {
            return "eq";
        }
        return "contains";
    }

    operadoresFiltroColumna(col) {
        return OPERADORES_FILTRO_COLUMNA[this._tipoFiltroColumna(col)] || OPERADORES_FILTRO_COLUMNA.text;
    }

    _estadoFiltroColumnaEnviados(campo) {
        const actual = this.state.filtrosColumnasEnviados[campo];
        if (actual && typeof actual === "object") {
            return {
                operador: actual.operador || this._operadorPorDefectoColumna(campo),
                valor: actual.valor || "",
            };
        }
        return {
            operador: this._operadorPorDefectoColumna(campo),
            valor: typeof actual === "string" ? actual : "",
        };
    }

    etiquetaOperadorFiltroColumna(campo) {
        const estado = this._estadoFiltroColumnaEnviados(campo);
        const ops = this.operadoresFiltroColumna(this._columnaFiltroEnviados(campo) || { filtro: "text" });
        const op = ops.find((item) => item.valor === estado.operador);
        return op ? `Operador: ${op.etiqueta}` : "Operador";
    }

    columnaEnviadosEsOrdenable(col) {
        return Boolean(col) && col.ordenable !== false && col.tipo !== "none";
    }

    ordenarEnviadosPor(campo) {
        if (!campo) {
            return;
        }
        const actual = this.state.ordenEnviados || {};
        if (actual.campo === campo) {
            this.state.ordenEnviados = {
                campo,
                direccion: actual.direccion === "asc" ? "desc" : "asc",
            };
            return;
        }
        this.state.ordenEnviados = { campo, direccion: "asc" };
    }

    claseFlechaOrdenEnviados(campo, direccion) {
        const icono = direccion === "asc" ? "fa fa-caret-up" : "fa fa-caret-down";
        const actual = this.state.ordenEnviados || {};
        if (actual.campo === campo && actual.direccion === direccion) {
            return `${icono} o_fe_th_flecha_activa`;
        }
        return icono;
    }

    _valorOrdenEnviados(item, campo) {
        if (CAMPOS_MONTO_ORDEN_ENVIOS[campo]) {
            return Number(item[CAMPOS_MONTO_ORDEN_ENVIOS[campo]] || 0);
        }
        if (campo === "total_comprobante") {
            return Number(item.resumen_totalcomprobante || item.amount_total || 0);
        }
        if (campo === "contiene_error") {
            return item.contiene_error ? 1 : 0;
        }
        if (campo === "error_hacienda") {
            return item.error_hacienda ? 1 : 0;
        }
        if (campo === "error_sistema") {
            return item.error_sistema ? 1 : 0;
        }
        if (campo === "enviado") {
            return item.enviado_ok ? 1 : 0;
        }
        if (campo === "receptor") {
            return String(item.partner_id?.[1] || "Sin receptor");
        }
        if (campo === "fecha_documento") {
            return String(item.invoice_date || "");
        }
        if (campo === "fecha_envio") {
            return String(item.l10n_cr_fe_fecha_envio || "");
        }
        if (campo === "factura") {
            return String(item.name || "");
        }
        if (campo === "consecutivo") {
            return String(item.l10n_cr_fe_consecutivo || "");
        }
        if (campo === "tipo") {
            return String(item.l10n_cr_fe_tipo_comprobante || "");
        }
        if (campo === "estado") {
            return String(item.l10n_cr_fe_estado || "");
        }
        if (campo === "respuesta") {
            return this.respuestaHaciendaPreview(item);
        }
        return "";
    }

    _ordenarEnviados(lista) {
        const orden = this.state.ordenEnviados || {};
        const campo = orden.campo;
        if (!campo || !Array.isArray(lista) || lista.length < 2) {
            return lista;
        }
        const factor = orden.direccion === "desc" ? -1 : 1;
        return [...lista].sort((a, b) => {
            const va = this._valorOrdenEnviados(a, campo);
            const vb = this._valorOrdenEnviados(b, campo);
            if (typeof va === "number" && typeof vb === "number") {
                return (va - vb) * factor;
            }
            return String(va).localeCompare(String(vb), "es", {
                numeric: true,
                sensitivity: "base",
            }) * factor;
        });
    }

    filtroColumnaEnviados(campo) {
        return this._estadoFiltroColumnaEnviados(campo).valor;
    }

    operadorFiltroColumnaEnviados(campo) {
        return this._estadoFiltroColumnaEnviados(campo).operador;
    }

    alCambiarFiltroColumnaEnviados(campo, ev) {
        const actual = this._estadoFiltroColumnaEnviados(campo);
        this.state.filtrosColumnasEnviados = {
            ...this.state.filtrosColumnasEnviados,
            [campo]: { operador: actual.operador, valor: ev.target.value },
        };
    }

    alCambiarOperadorFiltroColumnaEnviados(campo, ev) {
        const actual = this._estadoFiltroColumnaEnviados(campo);
        this.state.filtrosColumnasEnviados = {
            ...this.state.filtrosColumnasEnviados,
            [campo]: { operador: ev.target.value || actual.operador, valor: actual.valor },
        };
    }

    etiquetaTipoComprobanteEnviado(move) {
        const codigo = String(move?.l10n_cr_fe_tipo_comprobante || "").trim();
        if (!codigo) {
            return "—";
        }
        const label = String(move?.l10n_cr_fe_tipo_comprobante_label || "").trim();
        if (label && label !== codigo) {
            if (label.startsWith(codigo)) {
                return label;
            }
            return `${codigo} · ${label}`;
        }
        const clave = codigo.padStart(2, "0").slice(-2);
        const fallback = ETIQUETAS_TIPO_COMPROBANTE_FE[clave] || ETIQUETAS_TIPO_COMPROBANTE_FE[codigo];
        return fallback ? `${codigo} · ${fallback}` : codigo;
    }

    _hayFiltrosColumnasEnviados() {
        return Object.values(this.state.filtrosColumnasEnviados || {}).some((entrada) => {
            const valor = entrada && typeof entrada === "object" ? entrada.valor : entrada;
            return Boolean(String(valor || "").trim());
        });
    }

    _parseNumeroFiltro(texto) {
        const t = String(texto ?? "").trim().replace(/\s/g, "");
        if (!t) {
            return NaN;
        }
        let normalizado = t;
        if (t.includes(",") && t.includes(".")) {
            normalizado = t.replace(/\./g, "").replace(",", ".");
        } else if (t.includes(",")) {
            normalizado = t.replace(",", ".");
        }
        const n = Number(normalizado);
        return Number.isFinite(n) ? n : NaN;
    }

    _parseFechaFiltroIso(texto) {
        const t = String(texto ?? "").trim();
        const iso = t.match(/^(\d{4})-(\d{2})-(\d{2})/);
        if (iso) {
            return `${iso[1]}-${iso[2]}-${iso[3]}`;
        }
        const cr = t.match(/^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})$/);
        if (cr) {
            const dia = cr[1].padStart(2, "0");
            const mes = cr[2].padStart(2, "0");
            const anio = cr[3].length === 2 ? `20${cr[3]}` : cr[3];
            return `${anio}-${mes}-${dia}`;
        }
        return "";
    }

    _fechaItemIso(valor) {
        if (!valor) {
            return "";
        }
        const texto = String(valor);
        const iso = texto.match(/^(\d{4})-(\d{2})-(\d{2})/);
        if (iso) {
            return `${iso[1]}-${iso[2]}-${iso[3]}`;
        }
        const parsed = new Date(valor);
        if (Number.isNaN(parsed.getTime())) {
            return "";
        }
        const y = parsed.getFullYear();
        const m = String(parsed.getMonth() + 1).padStart(2, "0");
        const d = String(parsed.getDate()).padStart(2, "0");
        return `${y}-${m}-${d}`;
    }

    _textosCoinciden(operador, filtro, textos) {
        const f = String(filtro || "").trim().toLowerCase();
        const valores = textos.map((valor) => String(valor ?? "").toLowerCase());
        if (operador === "eq") {
            return valores.some((valor) => valor === f);
        }
        if (operador === "neq") {
            return valores.every((valor) => valor !== f);
        }
        if (operador === "starts") {
            return valores.some((valor) => valor.startsWith(f));
        }
        if (operador === "ends") {
            return valores.some((valor) => valor.endsWith(f));
        }
        if (operador === "not_contains") {
            return valores.every((valor) => !valor.includes(f));
        }
        return valores.some((valor) => valor.includes(f));
    }

    _numerosCoinciden(operador, actual, filtro) {
        if (!Number.isFinite(actual) || !Number.isFinite(filtro)) {
            return false;
        }
        const eq = Math.abs(actual - filtro) < 0.005;
        if (operador === "eq") {
            return eq;
        }
        if (operador === "neq") {
            return !eq;
        }
        if (operador === "gt") {
            return actual > filtro;
        }
        if (operador === "gte") {
            return actual >= filtro;
        }
        if (operador === "lt") {
            return actual < filtro;
        }
        if (operador === "lte") {
            return actual <= filtro;
        }
        return eq;
    }

    _fechasCoinciden(operador, actualIso, filtroIso) {
        if (!actualIso || !filtroIso) {
            return false;
        }
        if (operador === "eq") {
            return actualIso === filtroIso;
        }
        if (operador === "gte") {
            return actualIso >= filtroIso;
        }
        if (operador === "lte") {
            return actualIso <= filtroIso;
        }
        return actualIso === filtroIso;
    }

    _cumpleFiltroColumnaEnviados(campo, { textos = [], numero = null, fecha = null } = {}) {
        const estado = this._estadoFiltroColumnaEnviados(campo);
        const valor = String(estado.valor || "").trim();
        if (!valor) {
            return true;
        }
        const operador = estado.operador || this._operadorPorDefectoColumna(campo);
        const tipo = this._tipoFiltroColumna(campo);
        if (tipo === "number") {
            const filtroNum = this._parseNumeroFiltro(valor);
            const actualNum = Number(numero);
            if (Number.isFinite(filtroNum) && Number.isFinite(actualNum)) {
                return this._numerosCoinciden(operador, actualNum, filtroNum);
            }
            return this._textosCoinciden("contains", valor, textos);
        }
        if (tipo === "date") {
            const filtroIso = this._parseFechaFiltroIso(valor);
            const actualIso = this._fechaItemIso(fecha);
            if (filtroIso && actualIso && operador !== "contains") {
                return this._fechasCoinciden(operador, actualIso, filtroIso);
            }
            return this._textosCoinciden(operador === "contains" ? "contains" : operador, valor, textos);
        }
        return this._textosCoinciden(operador, valor, textos);
    }

    _cumpleFiltroBoolColumna(flag, filtro) {
        const f = String(
            filtro && typeof filtro === "object" ? filtro.valor : filtro || "",
        ).trim().toLowerCase();
        if (!f) {
            return true;
        }
        const si = Boolean(flag);
        if (f === "si" || f === "sí" || f === "1" || f === "true") {
            return si;
        }
        if (f === "no" || f === "0" || f === "false") {
            return !si;
        }
        return true;
    }

    _cumpleFiltrosColumnasEnviados(item) {
        if (!this._hayFiltrosColumnasEnviados()) {
            return true;
        }
        const monto = (valor) => Number(valor || 0);
        return (
            this._cumpleFiltroColumnaEnviados("receptor", {
                textos: [item.partner_id?.[1] || "Sin receptor"],
            }) &&
            this._cumpleFiltroColumnaEnviados("fecha_documento", {
                textos: [this.formatFechaDocumento(item.invoice_date), item.invoice_date],
                fecha: item.invoice_date,
            }) &&
            this._cumpleFiltroColumnaEnviados("fecha_envio", {
                textos: [this.formatFechaHora(item.l10n_cr_fe_fecha_envio), item.l10n_cr_fe_fecha_envio],
                fecha: item.l10n_cr_fe_fecha_envio,
            }) &&
            this._cumpleFiltroColumnaEnviados("factura", { textos: [item.name] }) &&
            this._cumpleFiltroColumnaEnviados("consecutivo", { textos: [item.l10n_cr_fe_consecutivo] }) &&
            this._cumpleFiltroColumnaEnviados("tipo", {
                textos: [
                    item.l10n_cr_fe_tipo_comprobante,
                    item.l10n_cr_fe_tipo_comprobante_label,
                    this.etiquetaTipoComprobanteEnviado(item),
                ],
            }) &&
            this._cumpleFiltroColumnaEnviados("serv_gravados", {
                textos: [this.formatMontoSinMoneda(item.resumen_totalservgravados || 0)],
                numero: monto(item.resumen_totalservgravados),
            }) &&
            this._cumpleFiltroColumnaEnviados("serv_exentos", {
                textos: [this.formatMontoSinMoneda(item.resumen_totalservexentos || 0)],
                numero: monto(item.resumen_totalservexentos),
            }) &&
            this._cumpleFiltroColumnaEnviados("merc_gravadas", {
                textos: [this.formatMontoSinMoneda(item.resumen_totalmercanciasgravadas || 0)],
                numero: monto(item.resumen_totalmercanciasgravadas),
            }) &&
            this._cumpleFiltroColumnaEnviados("merc_exentas", {
                textos: [this.formatMontoSinMoneda(item.resumen_totalmercanciasexentas || 0)],
                numero: monto(item.resumen_totalmercanciasexentas),
            }) &&
            this._cumpleFiltroColumnaEnviados("total_gravado", {
                textos: [this.formatMontoSinMoneda(item.resumen_totalgravado || 0)],
                numero: monto(item.resumen_totalgravado),
            }) &&
            this._cumpleFiltroColumnaEnviados("total_exento", {
                textos: [this.formatMontoSinMoneda(item.resumen_totalexento || 0)],
                numero: monto(item.resumen_totalexento),
            }) &&
            this._cumpleFiltroColumnaEnviados("total_venta", {
                textos: [this.formatMontoSinMoneda(item.resumen_totalventa || 0)],
                numero: monto(item.resumen_totalventa),
            }) &&
            this._cumpleFiltroColumnaEnviados("total_descuentos", {
                textos: [this.formatMontoSinMoneda(item.resumen_totaldescuentos || 0)],
                numero: monto(item.resumen_totaldescuentos),
            }) &&
            this._cumpleFiltroColumnaEnviados("total_venta_neta", {
                textos: [this.formatMontoSinMoneda(item.resumen_totalventaneta || 0)],
                numero: monto(item.resumen_totalventaneta),
            }) &&
            this._cumpleFiltroColumnaEnviados("total_impuesto", {
                textos: [this.formatMontoSinMoneda(item.resumen_totalimpuesto || 0)],
                numero: monto(item.resumen_totalimpuesto),
            }) &&
            this._cumpleFiltroColumnaEnviados("total_comprobante", {
                textos: [this.formatMontoSinMoneda(item.resumen_totalcomprobante || item.amount_total || 0)],
                numero: monto(item.resumen_totalcomprobante || item.amount_total),
            }) &&
            this._cumpleFiltroColumnaEnviados("estado", {
                textos: [item.l10n_cr_fe_estado, this.estadoLabel(item.l10n_cr_fe_estado)],
            }) &&
            this._cumpleFiltroBoolColumna(
                item.contiene_error,
                this._estadoFiltroColumnaEnviados("contiene_error"),
            ) &&
            this._cumpleFiltroBoolColumna(
                item.error_hacienda,
                this._estadoFiltroColumnaEnviados("error_hacienda"),
            ) &&
            this._cumpleFiltroBoolColumna(
                item.error_sistema,
                this._estadoFiltroColumnaEnviados("error_sistema"),
            ) &&
            this._cumpleFiltroBoolColumna(
                item.enviado_ok,
                this._estadoFiltroColumnaEnviados("enviado"),
            ) &&
            this._cumpleFiltroColumnaEnviados("respuesta", {
                textos: [this.respuestaHaciendaPreview(item), item.l10n_cr_fe_mensaje_hacienda],
            })
        );
    }

    formatFecha(fecha) {
        if (!fecha) {
            return "";
        }
        const d = new Date(fecha);
        const ahora = new Date();
        const diff = Math.floor((ahora - d) / 60000);
        if (diff < 1) {
            return "ahora";
        }
        if (diff < 60) {
            return `hace ${diff} min`;
        }
        if (diff < 1440) {
            return `hace ${Math.floor(diff / 60)}h`;
        }
        return d.toLocaleDateString("es-CR");
    }

    formatFechaDocumento(fecha) {
        if (!fecha) {
            return "—";
        }
        const texto = String(fecha).slice(0, 10);
        if (/^\d{4}-\d{2}-\d{2}$/.test(texto)) {
            const [anio, mes, dia] = texto.split("-").map(Number);
            return new Date(anio, mes - 1, dia).toLocaleDateString("es-CR");
        }
        const parsed = new Date(fecha);
        if (Number.isNaN(parsed.getTime())) {
            return "—";
        }
        return parsed.toLocaleDateString("es-CR");
    }

    formatFechaHora(fecha) {
        if (!fecha) {
            return "—";
        }
        const parsed = new Date(fecha);
        if (Number.isNaN(parsed.getTime())) {
            return "—";
        }
        return parsed.toLocaleString("es-CR", {
            dateStyle: "short",
            timeStyle: "short",
        });
    }
}

registry.category("actions").add("fe_cr.Dashboard", FEDashboard);
