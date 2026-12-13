/** @odoo-module **/

import { Component, proxy, onWillStart, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

export class AE360Dashboard extends Component {
    static template = "ae360.Dashboard";
    props = useProps({ ...standardActionServiceProps });

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.state = proxy({
            cargando: true,
            pestanaActiva: "",
            pestanas: [],
            modulosLista: [],
            baseDatos: "",
            errorCarga: "",
            esAdministrador: false,
            puedeSesionCaja: false,
            esCajero: false,
            esCobrador: false,
            cajaOperacion: {},
            configCajas: null,
            cajasDisponibles: [],
            tiposPago: [],
            guardandoCajas: false,
            configImpresion: null,
            guardandoImpresion: false,
            configImagenes: null,
            guardandoImagenes: false,
            sincronizandoImagenes: false,
            mensajeProgresoImagenes: "",
            configBusqueda: null,
            guardandoBusqueda: false,
        });
        onWillStart(() => this.cargarDashboard());
    }

    async cargarDashboard() {
        this.state.cargando = true;
        try {
            const data = await this.orm.call("ae360.config.panel", "obtener_dashboard_inicial", []);
            const pestanas = data.pestanas || [];
            this.state.pestanas = pestanas;
            this.state.modulosLista = data.modulos_lista || [];
            this.state.baseDatos = data.base_datos || "";
            this.state.errorCarga = "";
            if (!this.state.pestanaActiva && pestanas.length) {
                this.state.pestanaActiva = pestanas[0].id;
            }
            this.state.esAdministrador = !!data.es_administrador;
            this.state.puedeSesionCaja = !!data.puede_sesion_caja;
            this.state.esCajero = !!data.es_cajero;
            this.state.esCobrador = !!data.es_cobrador;
            this.state.cajaOperacion = data.caja_operacion || {};
            this.state.configCajas = data.config_cajas ? { ...data.config_cajas } : null;
            this.state.cajasDisponibles = data.cajas_disponibles || [];
            this.state.tiposPago = (data.tipos_pago || []).map((tipo) => ({ ...tipo }));
            this.state.configImpresion = data.config_impresion ? { ...data.config_impresion } : null;
            this.state.configImagenes = data.config_imagenes ? { ...data.config_imagenes } : null;
            this.state.configBusqueda = data.config_busqueda ? { ...data.config_busqueda } : null;
        } catch (error) {
            this.state.pestanas = [];
            this.state.modulosLista = [];
            this.state.errorCarga = error?.data?.message || error?.message || String(error);
            this.notification.add(_t("No se pudo cargar la configuración AE360."), { type: "danger" });
            console.error(error);
        } finally {
            this.state.cargando = false;
        }
    }

    seleccionarPestana(id) {
        this.state.pestanaActiva = id;
    }

    abrirInstalador() {
        return this.action.doAction("ae360.action_ae360_installer");
    }

    abrirDocumentacion() {
        window.open("http://172.16.12.128:8080", "_blank");
    }

    abrirSesionCaja() {
        return this.action.doAction("ae360_cash_register.action_ae360_open_cash_session");
    }

    abrirFacturasPorCobrar() {
        return this.action.doAction("ae360_cash_register.action_ae360_invoices_to_collect");
    }

    abrirFacturasCliente() {
        return this.action.doAction("account.action_move_out_invoice");
    }

    onCajaDefaultChange(ev) {
        if (!this.state.configCajas) {
            return;
        }
        const value = parseInt(ev.target.value, 10);
        this.state.configCajas.default_register_id = Number.isNaN(value) ? false : value;
    }

    onToleranciaChange(ev) {
        if (this.state.configCajas) {
            this.state.configCajas.diff_tolerance = ev.target.value;
        }
    }

    onFlujoFacturacionChange(ev) {
        if (this.state.configCajas) {
            this.state.configCajas.flujo_facturacion = ev.target.value;
        }
    }

    onDiarioEgresoChange(ev) {
        if (!this.state.configCajas) {
            return;
        }
        const value = parseInt(ev.target.value, 10);
        this.state.configCajas.simple_expense_journal_id = Number.isNaN(value) ? false : value;
    }

    async guardarConfigCajas() {
        if (!this.state.configCajas) {
            return;
        }
        this.state.guardandoCajas = true;
        try {
            await this.orm.call("ae360.config.panel", "guardar_config_cajas", [{
                default_register_id: this.state.configCajas.default_register_id || false,
                diff_tolerance: parseFloat(this.state.configCajas.diff_tolerance) || 0,
                flujo_facturacion: this.state.configCajas.flujo_facturacion || "caja_directa",
                simple_expense_journal_id: this.state.configCajas.simple_expense_journal_id || false,
            }]);
            this.notification.add(_t("Configuración de cajas guardada."), { type: "success" });
        } catch (error) {
            this.notification.add(_t("No se pudo guardar la configuración de cajas."), { type: "danger" });
            console.error(error);
        } finally {
            this.state.guardandoCajas = false;
        }
    }

    onTipoPagoChange(tipoId, field, ev) {
        const tipo = this.state.tiposPago.find((row) => row.id === tipoId);
        if (!tipo) {
            return;
        }
        if (field === "is_cash" || field === "requires_reference" || field === "active") {
            tipo[field] = ev.target.checked;
        } else {
            tipo[field] = ev.target.value;
        }
    }

    async guardarTipoPago(tipoId) {
        const tipo = this.state.tiposPago.find((row) => row.id === tipoId);
        if (!tipo) {
            return;
        }
        try {
            await this.orm.call("ae360.config.panel", "guardar_tipo_pago", [tipoId, {
                name: tipo.name,
                is_cash: !!tipo.is_cash,
                requires_reference: !!tipo.requires_reference,
                active: !!tipo.active,
            }]);
            this.notification.add(_t("Tipo de pago actualizado."), { type: "success" });
        } catch (error) {
            this.notification.add(_t("No se pudo guardar el tipo de pago."), { type: "danger" });
            console.error(error);
        }
    }

    onConfigImpresionChange(field, ev) {
        if (!this.state.configImpresion) {
            return;
        }
        const target = ev.target;
        if (target.type === "checkbox") {
            this.state.configImpresion[field] = target.checked;
        } else if (target.type === "number") {
            this.state.configImpresion[field] = target.value;
        } else {
            this.state.configImpresion[field] = target.value;
        }
    }

    async guardarConfigImpresion() {
        if (!this.state.configImpresion) {
            return;
        }
        this.state.guardandoImpresion = true;
        try {
            await this.orm.call("ae360.config.panel", "guardar_config_impresion", [this.state.configImpresion]);
            this.notification.add(_t("Configuración de impresión guardada."), { type: "success" });
        } catch (error) {
            this.notification.add(_t("No se pudo guardar la configuración de impresión."), { type: "danger" });
            console.error(error);
        } finally {
            this.state.guardandoImpresion = false;
        }
    }

    onConfigImagenesChange(field, ev) {
        if (!this.state.configImagenes) {
            return;
        }
        const target = ev.target;
        if (target.type === "checkbox") {
            this.state.configImagenes[field] = target.checked;
        } else {
            this.state.configImagenes[field] = target.value;
        }
    }

    async guardarConfigImagenes() {
        if (!this.state.configImagenes) {
            return;
        }
        this.state.guardandoImagenes = true;
        try {
            await this.orm.call("ae360.config.panel", "guardar_config_imagenes", [this.state.configImagenes]);
            this.notification.add(_t("Configuración de imágenes guardada."), { type: "success" });
        } catch (error) {
            this.notification.add(_t("No se pudo guardar la configuración de imágenes."), { type: "danger" });
            console.error(error);
        } finally {
            this.state.guardandoImagenes = false;
        }
    }

    async _lanzarAccionImagenes(metodo, mensajePreparando) {
        this.state.sincronizandoImagenes = true;
        this.state.mensajeProgresoImagenes = mensajePreparando;
        try {
            const accion = await this.orm.call("ae360.config.panel", metodo, []);
            if (accion && typeof accion === "object" && accion.type) {
                this.state.mensajeProgresoImagenes = _t("Abriendo pantalla de progreso…");
                await this.action.doAction(accion);
                return;
            }
            this.notification.add(_t("Operación completada."), { type: "success" });
        } catch (error) {
            const mensaje =
                error?.data?.message || error?.message || _t("No se pudo completar la operación.");
            this.notification.add(mensaje, { type: "danger" });
            console.error(error);
        } finally {
            this.state.sincronizandoImagenes = false;
            this.state.mensajeProgresoImagenes = "";
        }
    }

    sincronizarImagenes() {
        return this._lanzarAccionImagenes(
            "accion_sincronizar_imagenes",
            _t("Preparando sincronización con progreso…")
        );
    }

    emparejarImagenes() {
        return this._lanzarAccionImagenes(
            "accion_emparejar_imagenes",
            _t("Preparando emparejamiento…")
        );
    }

    onConfigBusquedaChange(field, ev) {
        if (!this.state.configBusqueda) {
            return;
        }
        const target = ev.target;
        if (target.type === "checkbox") {
            this.state.configBusqueda[field] = target.checked;
        } else if (field === "min_chars") {
            this.state.configBusqueda[field] = parseInt(target.value, 10) || 2;
        } else {
            this.state.configBusqueda[field] = target.value;
        }
    }

    async guardarConfigBusqueda() {
        if (!this.state.configBusqueda) {
            return;
        }
        this.state.guardandoBusqueda = true;
        try {
            await this.orm.call("ae360.config.panel", "guardar_config_busqueda", [this.state.configBusqueda]);
            this.notification.add(_t("Configuración de búsqueda guardada."), { type: "success" });
        } catch (error) {
            this.notification.add(_t("No se pudo guardar la configuración de búsqueda."), { type: "danger" });
            console.error(error);
        } finally {
            this.state.guardandoBusqueda = false;
        }
    }
}

registry.category("actions").add("ae360.Dashboard", AE360Dashboard);
