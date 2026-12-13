/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { useService } from "@web/core/utils/hooks";
import { Component, proxy, useProps, t } from "@odoo/owl";
import { useRecordObserver } from "@web/model/relational_model/utils";
import { formatearXmlLegible } from "@ae360_fe/fe_xml_format/fe_xml_format";

const feFormattedXmlFieldProps = {
    ...standardFieldProps,
    rows: t.number().optional(22),
};

export class FeFormattedXmlField extends Component {
    static template = "ae360_fe.FeFormattedXmlField";
    props = useProps(feFormattedXmlFieldProps);

    setup() {
        this.orm = useService("orm");
        this.state = proxy({ displayValue: "" });
        const refresh = async (record) => {
            const raw = (record.data[this.props.name] || "").trim();
            if (!raw) {
                this.state.displayValue = "";
                return;
            }
            if (raw.includes("\n") && raw.includes("<")) {
                this.state.displayValue = raw;
                return;
            }
            let formatted = formatearXmlLegible(raw);
            if (formatted === raw && raw.includes("<") && record.resModel === "account.move") {
                try {
                    formatted = await this.orm.call("account.move", "l10n_cr_fe_formatear_xml", [raw]);
                } catch {
                    formatted = formatearXmlLegible(raw);
                }
            }
            this.state.displayValue = formatted || raw;
        };
        useRecordObserver((record) => refresh(record));
        refresh(this.props.record);
    }

    copiarContenido(ev) {
        const textarea = ev.target.closest(".o_fe_formatted_xml_wrap")?.querySelector("textarea");
        if (!textarea?.value) {
            return;
        }
        navigator.clipboard.writeText(textarea.value);
    }
}

export const feFormattedXmlField = {
    component: FeFormattedXmlField,
    displayName: _t("XML formateado (FE)"),
    supportedTypes: ["text", "html"],
    extractProps: ({ attrs }) => ({
        rows: attrs.rows ? parseInt(attrs.rows, 10) : 22,
    }),
};

registry.category("fields").add("fe_formatted_xml", feFormattedXmlField);
