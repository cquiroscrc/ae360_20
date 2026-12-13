/** @odoo-module **/

import { Component, markup, useProps, t } from "@odoo/owl";
import { formatearXmlLegible } from "@ae360_fe/fe_xml_format/fe_xml_format";

function escapeHtml(texto) {
    return (texto || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
}

/** Quita HTML de resaltado previo (p. ej. si se guardó markup por error). */
function xmlTextoPlano(texto) {
    const bruto = (texto || "").trim();
    if (!bruto || !bruto.includes("o_fe_xml_")) {
        return bruto;
    }
    if (typeof document !== "undefined") {
        const div = document.createElement("div");
        div.innerHTML = bruto;
        return div.textContent || bruto;
    }
    return bruto.replace(/<[^>]+>/g, "");
}

/** Devuelve HTML con etiquetas/atributos coloreados (XML de confianza del servidor). */
export function xmlResaltarHtml(texto) {
    const formateado = formatearXmlLegible(xmlTextoPlano(texto));
    if (!formateado) {
        return "";
    }
    let html = escapeHtml(formateado);
    html = html.replace(
        /(&lt;\/?)([A-Za-z0-9_:.-]+)/g,
        '<span class="o_fe_xml_punct">$1</span><span class="o_fe_xml_tag">$2</span>',
    );
    html = html.replace(
        /(\s)([A-Za-z_:][A-Za-z0-9_:.-]*)=(&quot;[^&]*?&quot;)/g,
        '$1<span class="o_fe_xml_attr-name">$2</span>=<span class="o_fe_xml_attr-val">$3</span>',
    );
    html = html.replace(/(&gt;)/g, '<span class="o_fe_xml_punct">$1</span>');
    html = html.replace(/(&lt;\?[\s\S]*?\?&gt;)/g, '<span class="o_fe_xml_decl">$1</span>');
    return html;
}

export class FeXmlViewer extends Component {
    static template = "ae360_fe.FeXmlViewer";
    props = useProps({
        xml: t.string().optional(),
        onCopiar: t.function().optional(),
        emptyMessage: t.string().optional(),
    });

    get tieneContenido() {
        return !!(this.props.xml || "").trim();
    }

    get htmlResaltado() {
        return markup(xmlResaltarHtml(this.props.xml || ""));
    }

    copiarXml() {
        const texto = (this.props.xml || "").trim();
        if (!texto || !this.props.onCopiar) {
            return;
        }
        this.props.onCopiar(texto);
    }
}
