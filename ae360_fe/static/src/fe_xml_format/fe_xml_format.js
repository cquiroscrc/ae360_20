/** @odoo-module **/

/**
 * Formatea XML en el cliente (indentación básica) para vistas de lectura.
 * Para pretty-print completo, preferir account.move.l10n_cr_fe_formatear_xml en servidor.
 */
export function formatearXmlLegible(texto) {
    const raw = (texto || "").trim();
    if (!raw) {
        return "";
    }
    if (!raw.includes("<") || !raw.includes(">")) {
        return raw;
    }
    try {
        const parser = new DOMParser();
        const doc = parser.parseFromString(raw, "application/xml");
        if (doc.querySelector("parsererror")) {
            return raw;
        }
        const withDecl = new XMLSerializer().serializeToString(doc);
        const sinDecl = withDecl.replace(/^<\?xml[^?]*\?>\s*/i, "");
        const tokens = sinDecl.replace(/></g, ">\n<").split("\n");
        let indent = 0;
        const lineas = [];
        for (const linea of tokens) {
            const trozo = linea.trim();
            if (!trozo) {
                continue;
            }
            if (trozo.match(/^<\/[^>]+>/)) {
                indent = Math.max(0, indent - 1);
            }
            lineas.push("  ".repeat(indent) + trozo);
            if (
                trozo.match(/^<[^!?\/][^>]*[^/]>$/) &&
                !trozo.startsWith("<?") &&
                !trozo.includes("</")
            ) {
                indent += 1;
            }
        }
        return lineas.join("\n");
    } catch {
        return raw;
    }
}
