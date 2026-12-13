# -*- coding: utf-8 -*-
"""Garantiza vistas de lista CABYS si el XML no pudo crearlas (xmlid huérfano, validación, etc.)."""
import logging

_logger = logging.getLogger(__name__)

_ARCH_LISTA = """
<xpath expr="//list/field[@name='name']|//tree/field[@name='name']" position="after">
    <field name="l10n_cr_cabys" optional="show" string="Código CABYS"/>
</xpath>
"""

_DEFINICIONES_VISTAS = (
    {
        "nombre_xmlid": "product_template_tree_cabys_list",
        "referencia_padre": "product.product_template_tree_view",
        "modelo": "product.template",
        "titulo": "product.template.tree.cabys",
        "arch": _ARCH_LISTA,
    },
    {
        "nombre_xmlid": "product_product_tree_cabys_list",
        "referencia_padre": "product.product_product_tree_view",
        "modelo": "product.product",
        "titulo": "product.product.tree.cabys",
        "arch": _ARCH_LISTA,
    },
)


def asegurar_vistas_lista_cabys(env):
    """Crea las dos vistas lista si faltan o si el xmlid está roto."""
    Data = env["ir.model.data"]
    View = env["ir.ui.view"]
    modulo = "ae360_fe"

    for definicion in _DEFINICIONES_VISTAS:
        nombre = definicion["nombre_xmlid"]
        datos = Data.search([("module", "=", modulo), ("name", "=", nombre)], limit=1)
        if datos:
            vista = View.browse(datos.res_id)
            if vista.exists():
                continue
            datos.unlink()
            _logger.warning(
                "ae360_fe: el xmlid %s.%s apuntaba a una vista inexistente; se recrea.",
                modulo,
                nombre,
            )

        xmlid_completo = f"{modulo}.{nombre}"
        if env.ref(xmlid_completo, raise_if_not_found=False):
            continue

        padre = env.ref(definicion["referencia_padre"])
        try:
            vista = View.create(
                {
                    "name": definicion["titulo"],
                    "model": definicion["modelo"],
                    "inherit_id": padre.id,
                    "priority": 150,
                    "active": True,
                    "arch": definicion["arch"].strip(),
                }
            )
            Data.create(
                {
                    "name": nombre,
                    "module": modulo,
                    "model": "ir.ui.view",
                    "res_id": vista.id,
                }
            )
        except Exception:
            _logger.exception(
                "ae360_fe: no se pudo crear la vista lista %s (padre xmlid=%s).",
                xmlid_completo,
                definicion["referencia_padre"],
            )
            raise
        _logger.info(
            "ae360_fe: vista lista CABYS creada (%s, id=%s).",
            xmlid_completo,
            vista.id,
        )


def asegurar_parametros_ubicacion_cr_si_faltan(env):
    """Define parámetros de sync de ubicaciones solo si aún no existen en la base.

    La fuente oficial de barrios y códigos es el XLSX de Hacienda. Si no hay URL
    guardada, se rellena con la ruta pública conocida de la versión 4.4 (puede
    actualizarse en el panel AE360 FE (administración) si Hacienda cambia el archivo).
    """
    parametros = env["ir.config_parameter"].sudo()
    clave_url = "ae360_fe.ubicacion_cr_codificacion_url"
    url_hacienda_v44 = "https://www.hacienda.go.cr/docs/Codificacionubicacion_V4.4.xlsx"
    if parametros.get_param(clave_url) in (None, False, ""):
        parametros.set_param(clave_url, url_hacienda_v44)
        _logger.info(
            "ae360_fe: parámetro %s inicializado con la URL oficial de Hacienda (v4.4).",
            clave_url,
        )

    predeterminados = [
        ("ae360_fe.ubicacion_cr_sync_timeout", "120"),
        ("ae360_fe.ubicacion_cr_sync_enabled", "True"),
    ]
    for clave, valor in predeterminados:
        actual = parametros.get_param(clave)
        if actual in (None, False, ""):
            parametros.set_param(clave, valor)

    clave_farma = "ae360_fe.forma_farmaceutica_xlsx_url"
    url_farma = "https://www.hacienda.go.cr/docs/Nota_9_Codigo_Forma_Farmaceutica.xlsx"
    if parametros.get_param(clave_farma) in (None, False, ""):
        parametros.set_param(clave_farma, url_farma)

    from odoo.addons.ae360_fe.models.l10n_cr_cabys_catalog import URL_CABYS_BCCR_DEFECTO
    from odoo.addons.ae360_fe.models.l10n_cr_ciiu_correspondencia import URL_CIIU_HACIENDA_DEFECTO

    clave_cabys = "ae360_fe.cabys_source_url"
    if parametros.get_param(clave_cabys) in (None, False, ""):
        parametros.set_param(clave_cabys, URL_CABYS_BCCR_DEFECTO)
        _logger.info("ae360_fe: parámetro %s inicializado con URL BCCR por defecto.", clave_cabys)

    clave_ciiu = "ae360_fe.ciiu_correspondencia_url"
    if parametros.get_param(clave_ciiu) in (None, False, ""):
        parametros.set_param(clave_ciiu, URL_CIIU_HACIENDA_DEFECTO)
        _logger.info("ae360_fe: parámetro %s inicializado con URL Hacienda por defecto.", clave_ciiu)


def asegurar_secuencias_fe_companias(env):
    """Crea secuencias FE 01–09 por cada compañía (consecutivos básicos)."""
    companias = env["res.company"].sudo().search([])
    creadas = companias._l10n_cr_fe_asegurar_secuencias_basicas()
    _logger.info(
        "ae360_fe: secuencias FE básicas verificadas (%s registros para %s compañías).",
        len(creadas),
        len(companias),
    )


def eliminar_config_fe_ajustes_ae360_y_accion_antigua(env):
    """Elimina la herencia de vista en Ajustes → AE360 y la acción antigua de «Configuración FE».

    La configuración FE queda solo en la app «AE360 FE» (panel).
    """
    modulo = "ae360_fe"
    datos_vista = env["ir.model.data"].sudo().search(
        [
            ("module", "=", modulo),
            ("name", "=", "res_config_settings_view_form_ae360_fe"),
            ("model", "=", "ir.ui.view"),
        ],
        limit=1,
    )
    if datos_vista:
        vista = env["ir.ui.view"].sudo().browse(datos_vista.res_id)
        datos_vista.unlink()
        if vista.exists():
            hijas = env["ir.ui.view"].sudo().search([("inherit_id", "=", vista.id)])
            if hijas:
                env["ir.model.data"].sudo().search(
                    [("model", "=", "ir.ui.view"), ("res_id", "in", hijas.ids)]
                ).unlink()
                hijas.unlink()
            vista.unlink()
            _logger.info("ae360_fe: eliminada la vista que añadía FE en Ajustes → AE360.")

    datos_accion = env["ir.model.data"].sudo().search(
        [("module", "=", modulo), ("name", "=", "action_fe_settings")],
        limit=1,
    )
    if not datos_accion:
        return

    modelo_accion = datos_accion.model
    accion_id = datos_accion.res_id
    accion = env[modelo_accion].sudo().browse(accion_id)
    if not accion.exists():
        datos_accion.unlink()
        return

    accion_dashboard = env.ref("ae360_fe.action_fe_dashboard", raise_if_not_found=False)
    referencia_antigua = f"{modelo_accion},{accion_id}"
    menus = env["ir.ui.menu"].sudo().search([("action", "=", referencia_antigua)])
    if accion_dashboard and menus:
        menus.write({"action": f"ir.actions.client,{accion_dashboard.id}"})

    datos_accion.unlink()
    accion.unlink()
    _logger.info(
        "ae360_fe: eliminada la acción antigua action_fe_settings (%s).",
        modelo_accion,
    )


def eliminar_vistas_fe_en_formulario_compania(env):
    """Quita vistas heredadas de FE en res.company (configuración solo en el panel AE360 FE)."""
    # Hijas antes que la vista padre (FK inherit_id).
    entradas = [
        ("ae360_fe_reception", "view_company_form_fe_reception_auto", "ir.ui.view"),
        ("ae360_fe", "view_company_form_fe", "ir.ui.view"),
    ]
    Datos = env["ir.model.data"].sudo()
    for modulo, nombre_xml, modelo_esperado in entradas:
        datos = Datos.search(
            [
                ("module", "=", modulo),
                ("name", "=", nombre_xml),
                ("model", "=", modelo_esperado),
            ],
            limit=1,
        )
        if not datos:
            continue
        vista = env["ir.ui.view"].sudo().browse(datos.res_id)
        datos.unlink()
        if vista.exists():
            vista.unlink()
        _logger.info(
            "ae360_fe: eliminada vista FE en compañía (%s.%s).",
            modulo,
            nombre_xml,
        )


def renombrar_entrada_raiz_settings(env):
    """Menú lateral principal de la App Settings: nombre corto."""
    menu = env.ref("base_setup.menu_config", raise_if_not_found=False)
    if not menu:
        return
    if menu.name not in ("General Settings", "Ajustes generales"):
        return
    menu.sudo().write({"name": "Settings"})


def eliminar_menu_raiz_ae360_instalador_duplicado(env):
    """Quita el xmlid histórico ae360.menu_ae360_app_root si sigue abriendo el instalador."""
    Data = env["ir.model.data"].sudo()
    dato = Data.search(
        [
            ("module", "=", "ae360"),
            ("name", "=", "menu_ae360_app_root"),
            ("model", "=", "ir.ui.menu"),
        ],
        limit=1,
    )
    if not dato:
        return
    menu = env["ir.ui.menu"].sudo().browse(dato.res_id)
    if not menu.exists():
        dato.unlink()
        return
    act = menu.action
    if (
        act
        and act._name == "ir.actions.act_window"
        and getattr(act, "res_model", None) == "ae360.installer.wizard"
    ):
        menu.unlink()
        dato.unlink()
        _logger.warning(
            "ae360_fe: eliminado ae360.menu_ae360_app_root (apps); solo debe existir ae360_fe.menu_ae360_fe_app_raiz."
        )


def corregir_menus_raiz_abrian_instalador(env):
    """Antiguos datos pueden dejar la entrada AE360 FE enlazada al instalador.

    ``ir.ui.menu`` usa el campo Reference ``action``, no ``action_id``: por eso
    las versiones anteriores del hook no encontraban filas y la BD seguía mal.
    """
    try:
        accion_dashboard = env.ref("ae360_fe.action_fe_dashboard")
    except ValueError:
        return

    Menu = env["ir.ui.menu"].sudo()

    eliminar_menu_raiz_ae360_instalador_duplicado(env)

    nav_dashboard = env.ref("ae360_fe.menu_ae360_fe_nav_dashboard", raise_if_not_found=False)

    menu_app_xml = env.ref("ae360_fe.menu_ae360_fe_app_raiz", raise_if_not_found=False)
    if menu_app_xml:
        menu_app_xml.write(
            {
                "parent_id": False,
                "web_icon": "ae360_fe,static/src/img/icon.png",
                "action": False,
            }
        )
        if nav_dashboard:
            nav_dashboard.write({"action": accion_dashboard, "parent_id": menu_app_xml.id})

    menus_raiz = Menu.search([("parent_id", "=", False)])
    por_corregir = Menu.browse([])
    for menu in menus_raiz:
        act = menu.action
        if not act:
            continue
        if act._name != "ir.actions.act_window":
            continue
        if getattr(act, "res_model", None) != "ae360.installer.wizard":
            continue
        por_corregir |= menu

    if por_corregir:
        por_corregir.write({"action": False})
        if nav_dashboard:
            nav_dashboard.write({"action": accion_dashboard})
        _logger.info(
            "ae360_fe: %s menú(s) raíz con instalador desvinculado; dashboard en entrada hija.",
            len(por_corregir),
        )
    asegurar_xmlids_menu_app_ae360_fe(env)


def asegurar_xmlids_menu_app_ae360_fe(env):
    """Asegura que la app AE360 FE y sus secciones tengan xmlid (ir.model.data).

    Pine/Odoo obtienen el árbol de menús del endpoint `/web/webclient/load_menus`.
    Ese JSON incluye `xmlid` solo si existe un registro en `ir.model.data`.

    Si en alguna base el menú se creó por datos antiguos, por copia o por un hook
    (sin xmlid), el webclient no puede identificar la app por xmlid y Pine puede
    terminar sin subnav (`currentAppSections.length == 0` en la app actual).
    """
    Data = env["ir.model.data"].sudo()
    Menu = env["ir.ui.menu"].sudo()

    def _asegurar(xmlid_name, menu):
        if not menu or not menu.exists():
            return
        existente = Data.search(
            [("module", "=", "ae360_fe"), ("name", "=", xmlid_name), ("model", "=", "ir.ui.menu")],
            limit=1,
        )
        if existente:
            if existente.res_id != menu.id:
                existente.write({"res_id": menu.id})
            return
        Data.create(
            {
                "module": "ae360_fe",
                "name": xmlid_name,
                "model": "ir.ui.menu",
                "res_id": menu.id,
                "noupdate": True,
            }
        )

    # 1) Menú raíz visible de la app (en algunas BD existe sin xmlid).
    candidatos = Menu.search([("parent_id", "=", False), ("name", "=", "AE360 FE")])
    preferidos = candidatos.filtered(lambda m: (m.web_icon or "").startswith("ae360_fe"))
    menu_raiz = (preferidos[:1] or candidatos[:1])
    if not menu_raiz:
        # fallback: si el xml ya cargó, no hacemos nada.
        menu_raiz = env.ref("ae360_fe.menu_ae360_fe_app_raiz", raise_if_not_found=False)
    if not menu_raiz:
        return
    _asegurar("menu_ae360_fe_app_raiz", menu_raiz)

    # 2) Hijos esperados (solo si existen). Se buscan por nombre para soportar BD sin xmlid.
    hijos = Menu.search([("parent_id", "=", menu_raiz.id)])
    por_nombre = {m.name: m for m in hijos}
    _asegurar("menu_ae360_fe_nav_dashboard", por_nombre.get("Panel") or por_nombre.get("Dashboard"))

    mantenimiento = por_nombre.get("Mantenimiento FE")
    _asegurar("menu_ae360_fe_nav_mantenimiento_fe", mantenimiento)
    if mantenimiento:
        hijos_mant = Menu.search([("parent_id", "=", mantenimiento.id)])
        por_mant = {m.name: m for m in hijos_mant}
        _asegurar("menu_ae360_fe_nav_catalogos_hub", por_mant.get("Listas normativas") or por_mant.get("Catálogos FE"))
        sync_hub = por_mant.get("Sincronización")
        _asegurar("menu_ae360_fe_nav_sync_hub", sync_hub)
        if sync_hub:
            hijos_sync = Menu.search([("parent_id", "=", sync_hub.id)])
            por_sync = {m.name: m for m in hijos_sync}
            _asegurar("menu_ae360_fe_nav_inicializacion_catalogos", por_sync.get("Inicializar catálogos FE"))


def eliminar_asistente_sincronizacion_hacienda_obsoleto(env):
    """Quita menú, acción y vista del asistente combinado XSD+forma (sustituido por dos wizards)."""
    modulo = "ae360_fe"
    entradas = [
        ("menu_fe_sincronizacion_hacienda_xsd", "ir.ui.menu"),
        ("action_ae360_fe_sincronizacion_hacienda_wizard", "ir.actions.act_window"),
        ("view_ae360_fe_sincronizacion_hacienda_wizard_form", "ir.ui.view"),
    ]
    Datos = env["ir.model.data"].sudo()
    for nombre_xml, modelo in entradas:
        datos = Datos.search(
            [
                ("module", "=", modulo),
                ("name", "=", nombre_xml),
                ("model", "=", modelo),
            ],
            limit=1,
        )
        if not datos:
            continue
        registro = env[modelo].sudo().browse(datos.res_id)
        datos.unlink()
        if registro.exists():
            registro.unlink()
        _logger.info(
            "ae360_fe: eliminado obsoleto %s.%s (%s).",
            modulo,
            nombre_xml,
            modelo,
        )




def asegurar_contacto_consumidor_final_cr(env):
    """Garantiza el contacto genérico «Consumidor final» (tipo 06) para TE.

    Se crea sin compañía para que todas las empresas de la base puedan usarlo.
    """
    Partner = env["res.partner"].sudo()
    contacto = Partner.l10n_cr_fe_get_consumidor_final()
    if not contacto:
        contacto = Partner.create(
            {
                "name": "Consumidor final",
                "l10n_cr_cedula_tipo": "06",
                "customer_rank": 1,
                "company_id": False,
                "comment": "Contacto genérico AE360 FE para Tiquete Electrónico (Hacienda CR).",
            }
        )
    elif contacto.company_id:
        contacto.write({"company_id": False})
    Data = env["ir.model.data"].sudo()
    if contacto and not Data.search(
        [("module", "=", "ae360_fe"), ("name", "=", "partner_consumidor_final_cr")],
        limit=1,
    ):
        Data.create(
            {
                "module": "ae360_fe",
                "name": "partner_consumidor_final_cr",
                "model": "res.partner",
                "res_id": contacto.id,
                "noupdate": True,
            }
        )
    _logger.info("ae360_fe: contacto «Consumidor final» (tipo 06) creado o verificado.")


def asegurar_codigos_hacienda_en_impuestos(env):
    """Asigna códigos Nota 8 / 8.1 en impuestos existentes de todas las compañías."""
    actualizados = env["account.tax"]._l10n_cr_fe_asegurar_codigos_hacienda_basicos()
    _logger.info(
        "ae360_fe: códigos Hacienda aplicados en %s impuestos existentes.",
        actualizados,
    )


def asegurar_interfaz_fe_operativa_tras_instalar(env):
    """Desbloquea el panel FE si las semillas locales del módulo están listas.

    CABYS y ubicaciones se sincronizan luego (asistente o cron) y no deben
    impedir configurar la compañía ni trabajar con el módulo.
    """
    estado = env["ae360.fe.catalogos.estado"]
    if estado.catalogos_fe_obligatorios_listos():
        return
    if estado.semillas_locales_modulo_listas():
        estado.marcar_revision_inicial_completada()
        _logger.info(
            "ae360_fe: interfaz operativa con semillas locales; CABYS y ubicaciones "
            "pendientes de sincronizar."
        )


def post_init_hook(env):
    """Instalación inicial del módulo.

    Odoo 19+ llama el hook como ``post_init_hook(env)`` (un solo argumento).
    La firma antigua ``(cr, registry)`` provoca TypeError al instalar.
    """
    asegurar_contacto_consumidor_final_cr(env)
    asegurar_vistas_lista_cabys(env)
    asegurar_parametros_ubicacion_cr_si_faltan(env)
    asegurar_secuencias_fe_companias(env)
    asegurar_codigos_hacienda_en_impuestos(env)
    asegurar_interfaz_fe_operativa_tras_instalar(env)
    eliminar_config_fe_ajustes_ae360_y_accion_antigua(env)
    eliminar_vistas_fe_en_formulario_compania(env)
    renombrar_entrada_raiz_settings(env)
    corregir_menus_raiz_abrian_instalador(env)
    asegurar_xmlids_menu_app_ae360_fe(env)
    eliminar_asistente_sincronizacion_hacienda_obsoleto(env)
    for compania in env["res.company"].sudo().search([("l10n_cr_fe_habilitado", "=", True)], limit=1):
        compania._l10n_cr_fe_sincronizar_cron_emision()
