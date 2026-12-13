/** @odoo-module **/

function _ventana(name, res_model, context) {
    const action = {
        type: "ir.actions.act_window",
        name,
        res_model,
        view_mode: "list,form",
        views: [[false, "list"], [false, "form"]],
        target: "current",
    };
    if (context) action.context = context;
    return action;
}

export const CATALOGO_TARJETAS = [
    { key: "cabys",                          label: "Catálogo CABYS",        icon: "fa-tags",          title: "CABYS oficial (BCCR / Hacienda).",        syncMethod: "sincronizarCatalogoCabysDesdeDashboard" },
    { key: "forma_farmaceutica",             label: "Formas farmacéuticas",  icon: "fa-medkit",        title: "Catálogo formas farmacéuticas FE.",        syncMethod: "sincronizarFormasFarmaceuticasDesdeDashboard" },
    { key: "unidad_medida_fe",               label: "Unidades medida FE",    icon: "fa-balance-scale", title: "Unidades Nota 15." },
    { key: "tipo_codigo_comercial_fe",       label: "Códigos comerciales",   icon: "fa-barcode",       title: "Tipo código comercial Nota 12." },
    { key: "tipo_transaccion_fe",            label: "Tipos transacción",     icon: "fa-exchange",      title: "Tipos de transacción Nota 22." },
    { key: "tipo_documento_otros_cargos_fe", label: "Otros cargos",          icon: "fa-file-text-o",   title: "Tipo documento otros cargos Nota 16." },
    { key: "catalogo_codigo_fe",             label: "Códigos catálogo FE",   icon: "fa-list",          title: "Códigos Hacienda." },
    { key: "catalogo_familia_fe",            label: "Familias catálogo",     icon: "fa-sitemap",       title: "Familias de catálogo FE." },
    { key: "ciiu",                           label: "CIIU correspondencia",  icon: "fa-industry",      title: "Correspondencia CIIU ATV.",               syncMethod: "sincronizarCorrespondenciaCiiuDesdeDashboard" },
    { key: "provincia",                      label: "Provincias CR",         icon: "fa-map-marker",    title: "Provincias territoriales." },
    { key: "canton",                         label: "Cantones CR",           icon: "fa-map",           title: "Cantones." },
    { key: "distrito",                       label: "Distritos CR",          icon: "fa-map-o",         title: "Distritos." },
    { key: "barrio",                         label: "Barrios CR",            icon: "fa-map-pin",       title: "Barrios." },
    { key: "impuesto",                       label: "Impuestos",             icon: "fa-percent",       title: "Impuestos de venta/compra." },
    { key: "producto",                       label: "Productos",             icon: "fa-cube",          title: "Plantillas de producto." },
    { key: "contacto",                       label: "Contactos",             icon: "fa-address-book",  title: "Partners / contactos." },
];

export const CATALOGO_VENTANAS = {
    cabys:                         _ventana("Catálogo CABYS",                              "l10n_cr.cabys.catalog"),
    forma_farmaceutica:            _ventana("Formas farmacéuticas FE",                     "l10n_cr.forma.farmaceutica"),
    unidad_medida_fe:              _ventana("Unidades de medida FE (Nota 15)",             "l10n_cr.unidad_medida_fe"),
    tipo_codigo_comercial_fe:      _ventana("Tipo código comercial FE (Nota 12)",          "l10n_cr.tipo_codigo_comercial_fe"),
    tipo_transaccion_fe:           _ventana("Tipos de transacción (Nota 22)",              "l10n_cr.tipo_transaccion_fe"),
    tipo_documento_otros_cargos_fe:_ventana("Tipo documento otros cargos (Nota 16)",       "l10n_cr.tipo_documento_otros_cargos_fe"),
    catalogo_codigo_fe:            _ventana("Códigos catálogo FE (Hacienda)",              "l10n_cr.codigo_catalogo_fe"),
    catalogo_familia_fe:           _ventana("Familias catálogo FE",                        "l10n_cr.catalogo_familia_fe"),
    ciiu:                          _ventana("Correspondencia CIIU (ATV / TRIBU-CR)",       "l10n_cr.ciiu.correspondencia", { search_default_activos: 1 }),
    provincia:                     _ventana("Provincias CR",                               "l10n_cr.ubicacion.provincia"),
    canton:                        _ventana("Cantones CR",                                 "l10n_cr.ubicacion.canton"),
    distrito:                      _ventana("Distritos CR",                                "l10n_cr.ubicacion.distrito"),
    barrio:                        _ventana("Barrios CR",                                  "l10n_cr.ubicacion.barrio"),
    impuesto:                      _ventana("Impuestos",                                   "account.tax"),
    producto:                      _ventana("Productos",                                   "product.template"),
    contacto:                      _ventana("Contactos",                                   "res.partner"),
};
