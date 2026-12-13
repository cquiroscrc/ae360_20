/** @odoo-module **/

const RE_SEPARADOR = /\n\n—{20,}\n\n/;
const RE_CABECERA = /^===\s*(.+?)\s*—\s*([^=]+?)\s*===(?:\s*\[([^\]]+)\])?\s*$/;
const RE_LINEA_FECHA = /^(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})\s{2,}(.*)$/;
const RE_PASO = /^\s*(?:•\s*)?\[([^\]]+)\]\s*(.*?)(?::\s*(.*))?$/;

const PRIORIDAD_ESTADO = {
    OK: 4,
    Éxito: 4,
    omitido: 3,
    Omitido: 3,
    Error: 3,
    "En curso": 2,
    Pendiente: 1,
};

const ETIQUETA_RESULTADO = {
    OK: "Éxito",
    Error: "Error",
    "En curso": "En curso",
    Pendiente: "Pendiente",
    omitido: "Omitido",
    Omitido: "Omitido",
};

function prioridadEstado(estado) {
    return PRIORIDAD_ESTADO[estado] || 0;
}

function instanteLog(fecha) {
    const m = (fecha || "").match(/^(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2}:\d{2})/);
    if (!m) {
        return 0;
    }
    return new Date(`${m[1]}T${m[2]}:${m[3]}:${m[4]}`).getTime() || 0;
}

function etiquetaResultado(estado) {
    return ETIQUETA_RESULTADO[estado] || estado || "";
}

function clavePaso(paso, detalle) {
    return `${(paso || "").trim().toLowerCase()}|${(detalle || "").trim().toLowerCase()}`;
}

function parsearLinea(raw) {
    const linea = (raw || "").trimEnd();
    if (!linea.trim()) {
        return null;
    }
    const mFecha = linea.match(RE_LINEA_FECHA);
    if (mFecha) {
        const cuerpo = mFecha[2];
        const mPaso = cuerpo.match(RE_PASO);
        if (mPaso) {
            return {
                fecha: mFecha[1],
                estado: mPaso[1],
                paso: (mPaso[2] || "").trim(),
                detalle: (mPaso[3] || "").trim(),
            };
        }
        return { fecha: mFecha[1], paso: cuerpo.trim(), detalle: "", estado: "" };
    }
    const mCab = linea.match(RE_CABECERA);
    if (mCab) {
        return { cabecera: true, titulo: mCab[1], fecha: mCab[2], origen: mCab[3] || "" };
    }
    if (linea === "Pasos:") {
        return { seccion: true };
    }
    const mPaso = linea.match(RE_PASO);
    if (mPaso) {
        return {
            estado: mPaso[1],
            paso: (mPaso[2] || "").trim(),
            detalle: (mPaso[3] || "").trim(),
        };
    }
    return { paso: linea.trim(), detalle: "", estado: "" };
}

function itemAFila(item) {
    if (item.seccion || item.cabecera) {
        return null;
    }
    const paso = (item.paso || "").trim();
    const detalle = (item.detalle || "").trim();
    const estado = (item.estado || "").trim();
    const resultado = estado ? etiquetaResultado(estado) : "";
    const textoBusqueda = [item.fecha, paso, resultado, detalle].filter(Boolean).join(" ").toLowerCase();
    const esExito = estado === "OK" || resultado === "Éxito";
    return {
        id: `${item.fecha || ""}-${paso}-${resultado}`,
        fecha: item.fecha || "",
        paso,
        resultado,
        estadoRaw: estado,
        detalle,
        esError: estado === "Error",
        esOmitido: estado === "omitido" || estado === "Omitido",
        esCopiable: !!detalle && !esExito,
        busqueda: textoBusqueda,
    };
}

function debeReemplazarPaso(prev, item) {
    const pPrev = prioridadEstado(prev.estadoRaw);
    const pItem = prioridadEstado(item.estadoRaw);
    if (pItem > pPrev) {
        return true;
    }
    if (pItem < pPrev) {
        return false;
    }
    return instanteLog(item.fecha) >= instanteLog(prev.fecha);
}

function deduplicarFilas(filas) {
    const resultado = [];
    const porClave = new Map();
    for (const fila of filas) {
        if (!fila.estadoRaw) {
            resultado.push(fila);
            continue;
        }
        const clave = clavePaso(fila.paso, "");
        const prev = porClave.get(clave);
        if (!prev) {
            porClave.set(clave, { fila, idx: resultado.length });
            resultado.push(fila);
            continue;
        }
        if (debeReemplazarPaso(prev.fila, fila)) {
            resultado[prev.idx] = fila;
            porClave.set(clave, { fila, idx: prev.idx });
        }
    }
    return resultado;
}

/**
 * Convierte el texto de log FE en bloques con filas para tabla buscable.
 * @returns {{ bloques: Array<{titulo, fecha, origen, filas: Array}> }}
 */
export function parsearLogFeGrid(texto) {
    const bruto = (texto || "").trim();
    if (!bruto) {
        return { bloques: [] };
    }
    const bloques = [];
    for (const bloque of bruto.split(RE_SEPARADOR)) {
        const bloqueTrim = (bloque || "").trim();
        if (!bloqueTrim) {
            continue;
        }
        let titulo = "Registro";
        let fechaBloque = "";
        let origen = "";
        const items = [];
        for (const raw of bloqueTrim.split("\n")) {
            const p = parsearLinea(raw);
            if (!p) {
                continue;
            }
            if (p.cabecera) {
                titulo = p.titulo || titulo;
                fechaBloque = (p.fecha || "").trim();
                origen = p.origen || "";
                continue;
            }
            if (!p.fecha && fechaBloque) {
                p.fecha = fechaBloque;
            }
            items.push(p);
        }
        const filasRaw = items.map(itemAFila).filter(Boolean);
        const filas = deduplicarFilas(filasRaw);
        if (filas.length) {
            bloques.push({ titulo, fecha: fechaBloque, origen, filas });
        }
    }
    return { bloques };
}
