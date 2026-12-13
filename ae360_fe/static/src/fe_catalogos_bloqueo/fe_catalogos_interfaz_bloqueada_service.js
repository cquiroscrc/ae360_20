
/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { usePlugin } from "@odoo/owl";
import { ActionPlugin } from "@web/webclient/actions/action_plugin";
import { ORM } from "@web/core/orm_plugin";
import { NotificationPlugin } from "@web/core/notifications/notification_plugin";
import { session } from "@web/session";
import { rpc } from "@web/core/network/rpc";
import { _t } from "@web/core/l10n/translation";

const ETIQUETA_ASISTENTE = "ae360_fe.action_ae360_fe_inicializacion_catalogos_wizard";

/**
 * Alinea `session.ae360_fe_catalogos_bloqueado` con el servidor (ir.http solo lo envía al cargar la página).
 * Sin esto, el panel puede mostrar catálogos listos y el parche de acciones sigue bloqueando con un valor obsoleto.
 */
async function sincronizarBloqueoCatalogosFeConServidor(orm) {
    try {
        const estado = await orm.call(
            "ae360.fe.catalogos.estado",
            "obtener_estado_para_cliente",
            [],
        );
        session.ae360_fe_catalogos_bloqueado = Boolean(estado?.bloqueado);
    } catch {
        /* conservar session.ae360_fe_catalogos_bloqueado */
    }
}

function accionFePermitidaCuandoBloqueado(accion) {
    if (!accion || typeof accion !== "object") {
        return false;
    }
    if (accion.type === "ir.actions.act_window_close") {
        return true;
    }
    if (accion.type === "ir.actions.client") {
        if (accion.tag === "display_notification" || accion.tag === "reload_context" || accion.tag === "reload") {
            return true;
        }
        if (accion.tag === "fe_cr.Dashboard") {
            return true;
        }
        return false;
    }
    if (accion.type === "ir.actions.act_window") {
        const modelosPermitidos = [
            "ae360.fe.inicializacion.catalogos.wizard",
            "ae360.fe.sincronizacion.xsd.wizard",
            "ae360.fe.sincronizacion.forma.farmaceutica.wizard",
        ];
        if (modelosPermitidos.includes(accion.res_model)) {
            return true;
        }
    }
    return false;
}

async function cargarAccionParaComprobarFe(solicitud, contextoAdicional) {
    if (solicitud && typeof solicitud === "object" && solicitud.type) {
        return solicitud;
    }
    const kwargs = {};
    if (contextoAdicional) {
        kwargs.context = contextoAdicional;
    }
    return rpc("/web/action/load", {
        action_id: solicitud,
        kwargs,
    });
}

patch(ActionPlugin.prototype, {
    setup() {
        super.setup(...arguments);
        const orm = usePlugin(ORM);
        const notification = usePlugin(NotificationPlugin);
        const doActionOriginal = this.doAction.bind(this);
        const doActionButtonOriginal = this.doActionButton.bind(this);

        this.doAction = async (solicitudAccion, opciones = {}) => {
            if (session.ae360_fe_catalogos_bloqueado) {
                await sincronizarBloqueoCatalogosFeConServidor(orm);
            }
            if (!session.ae360_fe_catalogos_bloqueado) {
                return doActionOriginal(solicitudAccion, opciones);
            }
            try {
                const accionCargada = await cargarAccionParaComprobarFe(
                    solicitudAccion,
                    opciones.additionalContext,
                );
                if (!accionFePermitidaCuandoBloqueado(accionCargada)) {
                    notification.add(
                        _t(
                            "Catálogos FE incompletos o sin revisión inicial. Abra «Catálogos FE» → «Inicializar catálogos FE» o complete la descarga/importación."
                        ),
                        { type: "warning" },
                    );
                    await doActionOriginal(ETIQUETA_ASISTENTE, { additionalContext: opciones.additionalContext });
                    return;
                }
            } catch {
                return doActionOriginal(solicitudAccion, opciones);
            }
            return doActionOriginal(solicitudAccion, opciones);
        };

        this.doActionButton = async (params, opts = {}) => {
            if (session.ae360_fe_catalogos_bloqueado) {
                await sincronizarBloqueoCatalogosFeConServidor(orm);
            }
            if (!session.ae360_fe_catalogos_bloqueado) {
                return doActionButtonOriginal(params, opts);
            }
            if (params.type === "action" && params.name) {
                try {
                    const accionCargada = await cargarAccionParaComprobarFe(params.name, params.context);
                    if (!accionFePermitidaCuandoBloqueado(accionCargada)) {
                        notification.add(
                            _t(
                                "Catálogos FE incompletos o sin revisión inicial. Use el asistente «Inicializar catálogos FE»."
                            ),
                            { type: "warning" },
                        );
                        return;
                    }
                } catch {
                    return doActionButtonOriginal(params, opts);
                }
            }
            return doActionButtonOriginal(params, opts);
        };
    },
});