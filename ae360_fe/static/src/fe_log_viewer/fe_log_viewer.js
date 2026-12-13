/** @odoo-module **/

import { Component, proxy, useProps, t } from "@odoo/owl";
import { parsearLogFeGrid } from "./fe_log_format";

export class FeLogViewer extends Component {
    static template = "ae360_fe.FeLogViewer";
    props = useProps({
        texto: t.string().optional(),
        vacio: t.string().optional(),
        onCopiar: t.function().optional(),
    });

    setup() {
        this.busqueda = proxy({ valor: "" });
    }

    get tieneContenido() {
        return !!(this.props.texto || "").trim();
    }

    get datos() {
        return parsearLogFeGrid(this.props.texto || "");
    }

    get bloquesVisibles() {
        const q = (this.busqueda.valor || "").trim().toLowerCase();
        const bloques = [];
        for (const bloque of this.datos.bloques) {
            const filas = q
                ? bloque.filas.filter((f) => f.busqueda.includes(q))
                : bloque.filas;
            if (filas.length) {
                bloques.push({ ...bloque, filas });
            }
        }
        return bloques;
    }

    get totalFilas() {
        return this.datos.bloques.reduce((n, b) => n + b.filas.length, 0);
    }

    get filasVisibles() {
        return this.bloquesVisibles.reduce((n, b) => n + b.filas.length, 0);
    }

    onBuscar(ev) {
        this.busqueda.valor = ev.target.value || "";
    }

    limpiarBusqueda() {
        this.busqueda.valor = "";
    }

    claseBadge(resultado) {
        switch (resultado) {
            case "Éxito":
                return "badge rounded-pill text-bg-success";
            case "Error":
                return "badge rounded-pill text-bg-danger";
            case "En curso":
                return "badge rounded-pill text-bg-primary";
            case "Omitido":
                return "badge rounded-pill text-bg-secondary";
            case "Pendiente":
                return "badge rounded-pill text-bg-warning text-dark";
            default:
                return "";
        }
    }

    async copiarDetalle(texto) {
        const t = (texto || "").trim();
        if (!t || !this.props.onCopiar) {
            return;
        }
        await this.props.onCopiar(t);
    }
}
