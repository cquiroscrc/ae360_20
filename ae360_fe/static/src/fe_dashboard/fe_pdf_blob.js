/** @odoo-module **/

/**
 * Crea una object URL para un PDF en base64 y evita que el visor use el prefijo del stream como «nombre».
 */
export function construirPdfBlobUrl(pdfBase64, nombreArchivo = "comprobante.pdf") {
    const b64 = (pdfBase64 || "").trim();
    if (!b64) {
        return { url: "", nombre: nombreArchivo, revocar: () => {} };
    }
    const binario = atob(b64);
    const bytes = new Uint8Array(binario.length);
    for (let i = 0; i < binario.length; i++) {
        bytes[i] = binario.charCodeAt(i);
    }
    const blob = new Blob([bytes], { type: "application/pdf" });
    const url = URL.createObjectURL(blob);
    return {
        url,
        nombre: nombreArchivo || "comprobante.pdf",
        revocar: () => URL.revokeObjectURL(url),
    };
}

export function revocarPdfBlobUrl(estado) {
    if (estado?.pdfBlobRevocar) {
        try {
            estado.pdfBlobRevocar();
        } catch {
            /* ignore */
        }
        estado.pdfBlobRevocar = null;
    }
    if (estado) {
        estado.pdfDataUrl = "";
        estado.pdfNombre = "";
    }
}

export function aplicarPdfBlobEnEstado(estado, pdfBase64, nombreArchivo) {
    revocarPdfBlobUrl(estado);
    const b64 = (pdfBase64 || "").trim();
    if (!b64) {
        estado.tienePdf = false;
        return;
    }
    const { url, nombre, revocar } = construirPdfBlobUrl(b64, nombreArchivo);
    estado.pdfDataUrl = url;
    estado.pdfNombre = nombre;
    estado.pdfBlobRevocar = revocar;
    estado.tienePdf = true;
}
