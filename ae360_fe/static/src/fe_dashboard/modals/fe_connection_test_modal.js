/** @odoo-module **/

import { Component, useProps, t } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { _tFe } from "@ae360_fe/fe_dashboard/fe_dashboard_constants";

/**
 * Modal de resultado de prueba de conexión con Hacienda (incluye el sub-modal WAF HTML).
 * El padre conserva el estado reactivo y los métodos que mutan el estado;
 * este componente contiene exclusivamente helpers de presentación pura.
 */
export class FEConnectionTestModal extends Component {
    static template = "ae360_fe.FEConnectionTestModal";
    props = useProps({
        resultado: t.object().optional(),
        wafHtml: t.array(),
        wafIndice: t.number(),
        wafVisible: t.boolean(),
        wafMode: t.string(),
        onClose: t.function(),
        onAbrirWaf: t.function(),
        onCerrarWaf: t.function(),
        onCambiarPasoWaf: t.function(),
        onAlternarVistaWaf: t.function(),
    });

    // ── Delegates → parent callbacks ──────────────────────────────────────────

    cerrarModalPruebaConexion() { this.props.onClose(); }
    cerrarModalHtmlWafPrueba() { this.props.onCerrarWaf(); }
    alCambiarPasoHtmlWaf(ev) { this.props.onCambiarPasoWaf(ev); }
    alternarVistaHtmlWaf(modo) { this.props.onAlternarVistaWaf(modo); }

    abrirModalHtmlWafPrueba(indice = 0) {
        if (!(this.props.wafHtml || []).length) return;
        this.props.onAbrirWaf(indice);
    }

    abrirModalHtmlWafDesdePaso(paso) {
        const pasos = this.props.wafHtml || [];
        let indice = pasos.findIndex((p) => p.key === paso?.key);
        if (indice < 0) indice = 0;
        this.abrirModalHtmlWafPrueba(indice);
    }

    // ── Pure display helpers ───────────────────────────────────────────────────

    pasoHtmlWafActual() {
        const pasos = this.props.wafHtml || [];
        if (!pasos.length) return null;
        const idx = Math.min(Math.max(0, this.props.wafIndice || 0), pasos.length - 1);
        return pasos[idx];
    }

    tituloModalPruebaConexionHacienda() {
        return _tFe("Connection test result — Hacienda", "Resultado — prueba de conexión con Hacienda");
    }

    etiquetaAmbienteHacienda(ambiente) {
        const mapa = {
            staging: _tFe("Staging (sandbox)", "Pruebas (sandbox)"),
            produccion: _tFe("Production", "Producción"),
        };
        return mapa[ambiente] || ambiente || "—";
    }

    etiquetaModalPruebaAmbiente()           { return _tFe("Environment", "Ambiente"); }
    etiquetaModalPruebaTokenOAuth()         { return _tFe("OAuth2 token", "Token OAuth2"); }
    etiquetaModalPruebaBloqueoWaf()         { return _tFe("WAF/HTML block", "Bloqueo WAF/HTML"); }
    etiquetaModalPruebaBloqueoWafSospechado(){ return _tFe("Suspected", "Sospechado"); }
    etiquetaModalPruebaConectividadRecepcion(){ return _tFe("Reception connectivity", "Conectividad recepción"); }
    textoModalPruebaHttpMenor500()          { return _tFe("HTTP < 500 (does not prove credentials by itself)", "HTTP < 500 (no prueba credenciales por sí solo)"); }
    etiquetaModalPasosPrueba()              { return _tFe("Test steps", "Pasos de la prueba"); }
    etiquetaModalColumnaPaso()              { return _tFe("Step", "Paso"); }
    etiquetaModalColumnaEstado()            { return _tFe("Status", "Estado"); }
    etiquetaModalColumnaDetalle()           { return _tFe("Detail", "Detalle"); }
    etiquetaModalVerHtmlWaf()               { return _tFe("View WAF HTML", "Ver HTML del WAF"); }
    etiquetaModalCerrar()                   { return _tFe("Close", "Cerrar"); }
    etiquetaSiNo(valor)                     { return valor ? _tFe("Yes", "Sí") : _tFe("No", "No"); }

    esFilaErrorHacienda(campo) {
        return (campo || "").trim().startsWith("Error");
    }

    textoModalBloqueoRedHtml() {
        return _tFe("Network/HTML block (not a Hacienda JSON error).", "Bloqueo de red/HTML (no es error JSON de Hacienda).");
    }

    etiquetaOpcionPasoWaf(paso, indice) {
        return `${indice + 1}. ${this.tituloPasoPruebaHacienda(paso?.key)} (HTTP ${paso?.http ?? "—"})`;
    }

    claseAlertaPruebaConexion(r) {
        if (!r) return "alert-secondary";
        if (r.ok) return "alert-success";
        if (r.oauth_token_ok) return "alert-warning";
        if (r.bloqueo_red) return "alert-warning";
        return "alert-danger";
    }

    claseBadgeEstadoPasoPrueba(exito) { return exito ? "text-bg-success" : "text-bg-danger"; }
    etiquetaEstadoPasoPrueba(exito)   { return exito ? _tFe("Passed", "Correcto") : _tFe("Failed", "Falló"); }

    resumenTextoPruebaHacienda(r) {
        if (!r) return "";
        const codigos = {
            ok_all:              _tFe("All checks passed: OAuth2 token received and reception / invoices probes behaved as expected.", "Todas las comprobaciones pasaron: se obtuvo el token OAuth2 y las pruebas de recepción y comprobantes se comportaron como se esperaba."),
            oauth_ok_waf:        _tFe("OAuth2 token was obtained (ATV password accepted by the IdP), but one or more API steps returned an HTML page (WAF/proxy), not JSON from Hacienda.", "Se obtuvo el token OAuth2 (contraseña ATV aceptada por el IdP), pero uno o más pasos de la API devolvieron una página HTML (WAF/proxy), no JSON de Hacienda."),
            oauth_ok_partial:    _tFe("OAuth2 token was obtained (ATV password accepted by the IdP). One or more later probes failed; see the steps below.", "Se obtuvo el token OAuth2 (contraseña ATV aceptada por el IdP). Falló una o más pruebas posteriores; revise los pasos siguientes."),
            waf_no_cookie:       _tFe("Network block suspected: the response looks like HTML (WAF, proxy, or firewall), not JSON from Hacienda. If OAuth works from this server but API steps fail, paste the Cookie header from your browser into «Cookie WAF» on the Credentials tab and retry.", "Se sospecha bloqueo de red: la respuesta parece HTML (WAF, proxy o firewall), no JSON de Hacienda. Si OAuth funciona desde este servidor pero fallan los pasos de API, pegue el encabezado Cookie del navegador en «Cookie WAF» (Credenciales) y vuelva a probar."),
            waf_cookie_expired:  _tFe("Network block suspected: HTML response even with a configured WAF cookie. The cookie may have expired — copy a fresh Cookie header from the browser, save credentials, and retry.", "Se sospecha bloqueo de red: respuesta HTML aunque hay cookie WAF configurada. La cookie pudo caducar: copie un encabezado Cookie nuevo del navegador, guarde credenciales y vuelva a probar."),
            recep_no_oauth:      _tFe("The reception host returned HTTP < 500 (some connectivity), but no OAuth2 token was issued. Verify ATV user/password and that the environment matches the account.", "El host de recepción respondió con HTTP < 500 (hay algo de conectividad), pero no se emitió token OAuth2. Verifique usuario/contraseña ATV y que el ambiente coincida con la cuenta."),
            missing_credentials: _tFe("Configure ATV username and password before running this test (administrator must save the ATV password).", "Configure usuario y contraseña ATV antes de ejecutar la prueba (el administrador debe guardar la contraseña ATV)."),
            failed_generic:      _tFe("One or more checks failed; see the steps below for HTTP status and details.", "Una o más comprobaciones fallaron; revise los pasos siguientes para el estado HTTP y el detalle."),
        };
        return codigos[r.resumen_codigo] || codigos.failed_generic;
    }

    hintTextoPruebaHacienda(r) {
        if (!r?.hint_codigo) return "";
        const codigos = {
            waf_cookie_missing:  _tFe("Paste the full Cookie header from your browser (DevTools → Network) into «Cookie WAF» on the Credentials tab, save, and retry.", "Pegue el encabezado Cookie completo del navegador (Herramientas de desarrollo → Red) en «Cookie WAF» (Credenciales), guarde y vuelva a probar."),
            waf_cookie_expired:  _tFe("The saved WAF cookie may have expired. Open Hacienda/ATV in the browser, copy a fresh Cookie header, save credentials, and retry.", "La cookie WAF guardada pudo caducar. Abra Hacienda/ATV en el navegador, copie un encabezado Cookie nuevo, guarde credenciales y vuelva a probar."),
        };
        return codigos[r.hint_codigo] || "";
    }

    tituloPasoPruebaHacienda(key) {
        const codigos = {
            oauth_token:                    _tFe("OAuth2 access token (password grant)", "Token de acceso OAuth2 (grant password)"),
            recepcion_post_sin_bearer:      _tFe("Reception API — POST without Bearer (connectivity)", "API recepción — POST sin Bearer (conectividad)"),
            recepcion_post_con_bearer:      _tFe("Reception API — POST with Bearer", "API recepción — POST con Bearer"),
            comprobantes_get_bearer:        _tFe("Invoices API — GET with Bearer", "API comprobantes — GET con Bearer"),
        };
        return codigos[key] || key || "—";
    }

    detallePasoPruebaHacienda(paso) {
        if (!paso) return "";
        const codigos = {
            atv_session_ok: _tFe("ATV session obtained (token).", "Sesión ATV obtenida (token)."),
            html_waf_block: _tFe("HTML response (possible firewall, proxy, or WAF block). Not a normal JSON error from Hacienda.", "Respuesta HTML (posible firewall, proxy o bloqueo WAF). No es un error JSON normal de Hacienda."),
            api_error:      _tFe("API or network error (see detail).", "Error de API o red (ver detalle)."),
        };
        if (paso.detalle_codigo && codigos[paso.detalle_codigo]) return codigos[paso.detalle_codigo];
        return paso.detalle || "";
    }
}
