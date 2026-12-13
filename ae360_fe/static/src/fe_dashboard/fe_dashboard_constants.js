/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { session } from "@web/session";

function _idiomaEsUsuario() {
    const lang = (user.lang || session.user_context?.lang || "").toLowerCase();
    return lang.startsWith("es");
}

/** UI string: explicit Spanish when user locale is es_*; otherwise Odoo _t(). */
export function _tFe(en, es) {
    return _idiomaEsUsuario() ? es : _t(en);
}

export function fechaLocalIso(fecha = new Date()) {
    const t = new Date(fecha.getTime() - fecha.getTimezoneOffset() * 60000);
    return t.toISOString().slice(0, 10);
}
