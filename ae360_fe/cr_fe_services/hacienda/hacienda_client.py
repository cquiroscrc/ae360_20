# -*- coding: utf-8 -*-
"""Cliente HTTP mínimo para API Comprobantes Electrónicos (token + recepción + listados)."""

from __future__ import annotations

import base64
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import requests

from ..xml_core.key_generator import numero_identificacion_para_comprobante

_log = logging.getLogger(__name__)

# El WAF frente a api(-sandbox).comprobanteselectronicos.go.cr suele devolver 403 HTML si el
# User-Agent no parece un navegador. El IdP (Keycloak) suele ser más permisivo; usamos el mismo UA.
USER_AGENT_HACIENDA_CR = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:129.0) Gecko/20100101 Firefox/129.0"
)


def _cabeceras_http_hacienda(*, cookie_header: str = "", **extra: str) -> dict[str, str]:
    """Cabeceras comunes para IdP y API de comprobantes electrónicos.

    *cookie_header*: valor completo del encabezado ``Cookie`` copiado del navegador cuando
    el WAF (p. ej. Cloudflare) exige cookies de sesión además del User-Agent de navegador.
    """
    cabeceras: dict[str, str] = {
        "User-Agent": USER_AGENT_HACIENDA_CR,
        "Accept": "application/json",
    }
    cabeceras.update(extra)
    cookie = (cookie_header or "").strip()
    if cookie:
        cabeceras["Cookie"] = cookie
    return cabeceras


_CONFIG = {
    "staging": {
        # Sandbox oficial (api-sandbox + rut-stag) — ver documentación Hacienda / ATV.
        "token_url": (
            "https://idp.comprobanteselectronicos.go.cr/auth/realms/rut-stag/"
            "protocol/openid-connect/token"
        ),
        "logout_url": (
            "https://idp.comprobanteselectronicos.go.cr/auth/realms/rut-stag/"
            "protocol/openid-connect/logout"
        ),
        "client_id": "api-stag",
        "api_base": "https://api-sandbox.comprobanteselectronicos.go.cr",
        "recepcion": "/recepcion/v1/recepcion",
        # Listado/detalle con Bearer: debe ir bajo /recepcion/v1/ (mismo authorizer que POST).
        # /comprobantes/v1/comprobantes responde con error API Gateway tipo SigV4 al usar Bearer.
        "comprobantes": "/recepcion/v1/comprobantes",
    },
    "produccion": {
        "token_url": (
            "https://idp.comprobanteselectronicos.go.cr/auth/realms/rut/"
            "protocol/openid-connect/token"
        ),
        "logout_url": (
            "https://idp.comprobanteselectronicos.go.cr/auth/realms/rut/"
            "protocol/openid-connect/token/logout"
        ),
        "client_id": "api-prod",
        "api_base": "https://api.comprobanteselectronicos.go.cr",
        "recepcion": "/recepcion/v1/recepcion",
        "comprobantes": "/recepcion/v1/comprobantes",
    },
}


# Códigos Mensaje / EstadoMensaje en XML MensajeHacienda y respuestas resumidas de la API.
_ETIQUETAS_CODIGO_MENSAJE_HACIENDA = {
    "1": "Aceptado",
    "2": "En procesamiento",
    "3": "Rechazado",
}

_ETIQUETAS_IND_ESTADO_API = {
    "recibido": "Recibido (pendiente de procesar)",
    "procesando": "En procesamiento",
    "aceptado": "Aceptado",
    "rechazado": "Rechazado",
    "no_encontrado": "No encontrado en Hacienda",
    "timeout": "Timeout de red",
    "sin_conexion": "Sin conexión",
    "error_hacienda": "Error de Hacienda",
}


def normalizar_ind_estado_hacienda(valor: str) -> str:
    return (valor or "").strip().lower()


def mapear_ind_estado_hacienda_a_fe(ind_estado: str) -> str:
    """Mapea ind-estado / indEstado del API de recepción al estado interno Odoo."""
    ind = normalizar_ind_estado_hacienda(ind_estado)
    return {
        "recibido": "procesando",
        "procesando": "procesando",
        "aceptado": "aceptado",
        "rechazado": "rechazado",
    }.get(ind, "enviado" if ind else "")


def etiqueta_ind_estado_hacienda(ind_estado: str) -> str:
    ind = normalizar_ind_estado_hacienda(ind_estado)
    if ind in _ETIQUETAS_IND_ESTADO_API:
        return _ETIQUETAS_IND_ESTADO_API[ind]
    codigo = str(ind_estado or "").strip()
    return _ETIQUETAS_CODIGO_MENSAJE_HACIENDA.get(codigo, codigo)


def etiqueta_codigo_mensaje_hacienda(valor: str) -> str:
    v = str(valor or "").strip()
    if v in _ETIQUETAS_CODIGO_MENSAJE_HACIENDA:
        return f"{v} — {_ETIQUETAS_CODIGO_MENSAJE_HACIENDA[v]}"
    return v


def decodificar_respuesta_xml_hacienda_b64(texto_b64: str) -> str:
    raw = (texto_b64 or "").strip()
    if not raw:
        return ""
    try:
        return base64.b64decode(raw).decode("utf-8", errors="replace").strip()
    except Exception:  # noqa: BLE001
        return ""


def _texto_parece_html_bloqueo(texto: str) -> bool:
    """403 con página HTML suele ser WAF/firewall, no la API de Hacienda."""
    muestra = (texto or "").lstrip()[:120].lower()
    return muestra.startswith("<!doctype") or muestra.startswith("<html")


LIMITE_HTML_WAF_PANEL = 24_000


def _html_waf_para_panel(
    respuesta: requests.Response | None = None,
    texto: str | None = None,
) -> str:
    """Cuerpo HTML completo (truncado) para inspección en el panel cuando hay bloqueo WAF."""
    raw = ""
    if texto is not None:
        raw = (texto or "").strip()
    elif respuesta is not None:
        raw = (respuesta.text or "").strip()
    if not _texto_parece_html_bloqueo(raw):
        return ""
    if len(raw) > LIMITE_HTML_WAF_PANEL:
        return raw[:LIMITE_HTML_WAF_PANEL] + "\n\n… [truncado]"
    return raw


def _bloqueo_red_desde_respuesta(respuesta: requests.Response) -> bool:
    http = int(respuesta.status_code)
    return bool(http >= 400 and _texto_parece_html_bloqueo(respuesta.text or ""))


def _paso_panel_desde_sonda(
    sonda: dict[str, Any],
    *,
    key: str,
    titulo: str,
    **extra: Any,
) -> dict[str, Any]:
    paso: dict[str, Any] = {
        "key": key,
        "titulo": titulo,
        "url": str(sonda.get("url") or ""),
        "exito": bool(sonda.get("ok")),
        "http": sonda.get("http"),
        "latencia_ms": sonda.get("latencia_ms"),
        "detalle": str(sonda.get("detalle") or "")[:800],
        "detalle_codigo": str(sonda.get("detalle_codigo") or ""),
        "bloqueo_red": bool(sonda.get("bloqueo_red")),
        "html_waf": str(sonda.get("html_waf") or "")[:LIMITE_HTML_WAF_PANEL],
    }
    paso.update(extra)
    return paso


def detalle_respuesta_para_panel(
    respuesta: requests.Response | None,
    texto_caida: str | None = None,
) -> str:
    """
    Texto seguro para el panel: no vuelca HTML.
    Si la respuesta es JSON de Hacienda/Keycloak, extrae un mensaje corto.
    """
    if texto_caida:
        t = str(texto_caida).strip()
        if _texto_parece_html_bloqueo(t):
            return (
                "Respuesta HTML (posible firewall, proxy o bloqueo de red). "
                "No es un mensaje JSON de Hacienda."
            )
        if len(t) > 280:
            return t[:277].replace("\n", " ") + "…"
        return t.replace("\n", " ")
    if respuesta is None:
        return ""
    raw = (respuesta.text or "").strip()
    if _texto_parece_html_bloqueo(raw):
        return (
            "Respuesta HTML (posible firewall, proxy o bloqueo de red). "
            "No es un mensaje JSON de Hacienda."
        )
    tipo = (respuesta.headers.get("Content-Type") or "").lower()
    if "application/json" in tipo:
        try:
            datos = respuesta.json()
            if isinstance(datos, dict):
                msg = (
                    datos.get("error_description")
                    or datos.get("message")
                    or datos.get("error")
                    or datos.get("errorMessage")
                )
                if msg:
                    return str(msg)[:300]
        except ValueError:
            pass
    raw = raw.replace("\n", " ")
    if len(raw) > 280:
        return raw[:277] + "…"
    return raw


def _respuesta_api_recepcion_saludable(respuesta: requests.Response) -> bool:
    """Recepción sin Bearer: 401/400 JSON habitual; 403+HTML se considera bloqueo."""
    if respuesta.status_code >= 500:
        return False
    if respuesta.status_code == 403 and _texto_parece_html_bloqueo(respuesta.text):
        return False
    if respuesta.status_code in (200, 400, 401, 403, 404, 405, 415):
        return not _texto_parece_html_bloqueo(respuesta.text)
    return False


def _respuesta_get_comprobantes_saludable(respuesta: requests.Response) -> bool:
    """Listado con Bearer: 200 lista, 4xx JSON sin HTML."""
    if respuesta.status_code >= 500:
        return False
    if _texto_parece_html_bloqueo(respuesta.text):
        return False
    return respuesta.status_code < 500


def _sonda_post_recepcion_con_bearer(
    url_recepcion: str,
    bearer_token: str,
    timeout: int,
    cookie_header: str = "",
) -> dict[str, Any]:
    """POST mínimo con Bearer (comprueba sesión OAuth frente a recepción)."""
    inicio = time.perf_counter()
    cuerpo_minimo = {
        "clave": "",
        "fecha": "",
        "emisor": {"tipoIdentificacion": "02", "numeroIdentificacion": "0"},
        "receptor": {"tipoIdentificacion": "02", "numeroIdentificacion": "0"},
        "comprobanteXml": "",
    }
    try:
        respuesta = requests.post(
            url_recepcion,
            json=cuerpo_minimo,
            timeout=timeout,
            headers=_cabeceras_http_hacienda(
                cookie_header=cookie_header,
                **{
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {bearer_token}",
                },
            ),
        )
    except requests.RequestException as exc:
        ms = round((time.perf_counter() - inicio) * 1000, 1)
        return {
            "ok": False,
            "http": 0,
            "latencia_ms": ms,
            "url": url_recepcion,
            "detalle": detalle_respuesta_para_panel(None, str(exc)),
            "bloqueo_red": False,
            "html_waf": _html_waf_para_panel(texto=str(exc)),
        }
    ms = round((time.perf_counter() - inicio) * 1000, 1)
    ok = _respuesta_api_recepcion_saludable(respuesta)
    bloqueo_red = _bloqueo_red_desde_respuesta(respuesta)
    detalle = "" if ok else detalle_respuesta_para_panel(respuesta)
    detalle_codigo = ""
    if not ok:
        detalle_codigo = "html_waf_block" if bloqueo_red else "api_error"
    return {
        "ok": ok,
        "http": int(respuesta.status_code),
        "latencia_ms": ms,
        "url": url_recepcion,
        "detalle": detalle,
        "detalle_codigo": detalle_codigo,
        "bloqueo_red": bloqueo_red,
        "html_waf": _html_waf_para_panel(respuesta) if bloqueo_red else "",
    }


def _sonda_post_recepcion_sin_token(
    url_recepcion: str,
    timeout: int,
    cookie_header: str = "",
) -> dict[str, Any]:
    """POST mínimo sin Bearer (solo conectividad de la API)."""
    inicio = time.perf_counter()
    cuerpo_minimo = {
        "clave": "",
        "fecha": "",
        "emisor": {"tipoIdentificacion": "02", "numeroIdentificacion": "0"},
        "receptor": {"tipoIdentificacion": "02", "numeroIdentificacion": "0"},
        "comprobanteXml": "",
    }
    try:
        respuesta = requests.post(
            url_recepcion,
            json=cuerpo_minimo,
            timeout=timeout,
            headers=_cabeceras_http_hacienda(
                cookie_header=cookie_header,
                **{"Content-Type": "application/json"},
            ),
        )
    except requests.RequestException as exc:
        ms = round((time.perf_counter() - inicio) * 1000, 1)
        return {
            "ok": False,
            "http": 0,
            "latencia_ms": ms,
            "url": url_recepcion,
            "detalle": detalle_respuesta_para_panel(None, str(exc)),
            "bloqueo_red": False,
            "alcanzable_menor_500": False,
            "html_waf": _html_waf_para_panel(texto=str(exc)),
        }
    ms = round((time.perf_counter() - inicio) * 1000, 1)
    http = int(respuesta.status_code)
    bloqueo_red = _bloqueo_red_desde_respuesta(respuesta)
    ok = _respuesta_api_recepcion_saludable(respuesta)
    detalle = "" if ok else detalle_respuesta_para_panel(respuesta)
    detalle_codigo = ""
    if not ok:
        detalle_codigo = "html_waf_block" if bloqueo_red else "api_error"
    return {
        "ok": ok,
        "http": http,
        "latencia_ms": ms,
        "url": url_recepcion,
        "detalle": detalle,
        "detalle_codigo": detalle_codigo,
        "bloqueo_red": bloqueo_red,
        "alcanzable_menor_500": bool(0 < http < 500),
        "html_waf": _html_waf_para_panel(respuesta) if bloqueo_red else "",
    }


def _intentar_login_atv_password_grant(
    token_url: str,
    client_id: str,
    usuario_atv: str,
    contrasena_atv: str,
    timeout: int,
    cookie_header: str = "",
) -> tuple[dict[str, Any], str | None]:
    """
    Login real (grant password) como ``HaciendaClient``.
    Devuelve (diccionario sin token, access_token solo en memoria o None).
    """
    inicio = time.perf_counter()
    try:
        respuesta = requests.post(
            token_url,
            data={
                "grant_type": "password",
                "client_id": client_id,
                "username": usuario_atv,
                "password": contrasena_atv,
            },
            timeout=timeout,
            headers=_cabeceras_http_hacienda(
                cookie_header=cookie_header,
                **{"Content-Type": "application/x-www-form-urlencoded"},
            ),
        )
    except requests.RequestException as exc:
        ms = round((time.perf_counter() - inicio) * 1000, 1)
        salida = {
            "ok": False,
            "http": 0,
            "latencia_ms": ms,
            "url": token_url,
            "detalle": detalle_respuesta_para_panel(None, str(exc)),
            "bloqueo_red": False,
            "html_waf": _html_waf_para_panel(texto=str(exc)),
        }
        return salida, None
    ms = round((time.perf_counter() - inicio) * 1000, 1)
    token_memoria: str | None = None
    try:
        cuerpo = respuesta.json()
        if isinstance(cuerpo, dict):
            token_memoria = cuerpo.get("access_token")
    except ValueError:
        cuerpo = None
    bloqueo_red = _bloqueo_red_desde_respuesta(respuesta)
    ok = respuesta.status_code == 200 and bool(token_memoria)
    detalle = ""
    detalle_codigo = ""
    if ok:
        detalle = ""
        detalle_codigo = "atv_session_ok"
    else:
        detalle = detalle_respuesta_para_panel(respuesta)
        detalle_codigo = "html_waf_block" if bloqueo_red else "api_error"
    salida = {
        "ok": ok,
        "http": int(respuesta.status_code),
        "latencia_ms": ms,
        "url": token_url,
        "detalle": detalle,
        "detalle_codigo": detalle_codigo,
        "bloqueo_red": bloqueo_red,
        "html_waf": _html_waf_para_panel(respuesta) if bloqueo_red else "",
    }
    return salida, token_memoria if ok else None


def _sonda_get_comprobantes_con_bearer(
    url_comprobantes: str,
    bearer_token: str,
    timeout: int,
    cookie_header: str = "",
) -> dict[str, Any]:
    """GET listado mínimo con token (comprueba API con sesión)."""
    inicio = time.perf_counter()
    try:
        respuesta = requests.get(
            url_comprobantes,
            params={"offset": 0, "limit": 1},
            timeout=timeout,
            headers=_cabeceras_http_hacienda(
                cookie_header=cookie_header,
                **{"Authorization": f"Bearer {bearer_token}"},
            ),
        )
    except requests.RequestException as exc:
        ms = round((time.perf_counter() - inicio) * 1000, 1)
        return {
            "ok": False,
            "http": 0,
            "latencia_ms": ms,
            "url": url_comprobantes,
            "detalle": detalle_respuesta_para_panel(None, str(exc)),
            "bloqueo_red": False,
            "html_waf": _html_waf_para_panel(texto=str(exc)),
        }
    ms = round((time.perf_counter() - inicio) * 1000, 1)
    ok = _respuesta_get_comprobantes_saludable(respuesta)
    bloqueo_red = _bloqueo_red_desde_respuesta(respuesta)
    detalle = "" if ok else detalle_respuesta_para_panel(respuesta)
    detalle_codigo = ""
    if not ok:
        detalle_codigo = "html_waf_block" if bloqueo_red else "api_error"
    return {
        "ok": ok,
        "http": int(respuesta.status_code),
        "latencia_ms": ms,
        "url": url_comprobantes,
        "detalle": detalle,
        "detalle_codigo": detalle_codigo,
        "bloqueo_red": bloqueo_red,
        "html_waf": _html_waf_para_panel(respuesta) if bloqueo_red else "",
    }


def obtener_informe_monitoreo_hacienda(
    timeout: int = 12,
    *,
    usuario_atv: str | None = None,
    contrasena_atv: str | None = None,
    cookie_header: str | None = None,
) -> dict[str, Any]:
    """
    Monitoreo directo a Hacienda (sin terceros).

    Si se pasan **usuario_atv** y **contrasena_atv** (los mismos de la compañía en Odoo),
    intenta **login real** (grant password) contra cada ambiente y luego un GET a
    ``/comprobantes`` con el token (sin persistir el token en el informe).

    Si faltan credenciales, ``texto_aviso`` indica qué configurar; igualmente se
    muestran sondas mínimas de conectividad (POST recepción sin Bearer).
    """
    timeout = max(3, min(int(timeout or 12), 60))
    usuario = (usuario_atv or "").strip()
    contrasena = (contrasena_atv or "").strip()
    cookie = (cookie_header or "").strip()
    credenciales_ok = bool(usuario and contrasena)
    texto_aviso = ""
    if not credenciales_ok:
        texto_aviso = (
            "No hay credenciales ATV en la compañía activa. "
            "Configúrelas en la app «AE360 FE», pestaña «Credenciales». "
            "La contraseña ATV solo la gestiona el administrador del sistema."
        )

    entornos: list[dict[str, Any]] = []
    for clave_modo, etiqueta in (("staging", "Staging"), ("produccion", "Producción")):
        cfg = _CONFIG[clave_modo]
        url_recepcion = cfg["api_base"] + cfg["recepcion"]
        url_comprobantes = cfg["api_base"] + cfg["comprobantes"]

        if credenciales_ok:
            login_atv, token_mem = _intentar_login_atv_password_grant(
                cfg["token_url"],
                cfg["client_id"],
                usuario,
                contrasena,
                timeout,
                cookie,
            )
            if token_mem:
                api_con_token = _sonda_get_comprobantes_con_bearer(
                    url_comprobantes, token_mem, timeout, cookie
                )
            else:
                api_con_token = {
                    "ok": False,
                    "http": 0,
                    "latencia_ms": 0.0,
                    "url": url_comprobantes,
                    "detalle": "No se obtuvo token; no se llamó al listado de comprobantes.",
                    "omitido": True,
                }
            recepcion_red = _sonda_post_recepcion_sin_token(url_recepcion, timeout, cookie)
            estado = "OK" if login_atv["ok"] and api_con_token["ok"] else "ERROR"
            detalles_error = []
            if not login_atv["ok"]:
                detalles_error.append(f"Login ATV: {login_atv.get('detalle') or login_atv.get('http')}")
            if not api_con_token.get("ok"):
                detalles_error.append(
                    f"API comprobantes: {api_con_token.get('detalle') or api_con_token.get('http')}"
                )
            entornos.append(
                {
                    "clave": clave_modo,
                    "nombre": etiqueta,
                    "estado": estado,
                    "ultima_actualizacion": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "login_atv": login_atv,
                    "api_comprobantes": api_con_token,
                    "recepcion_sin_token": recepcion_red,
                    "ultimo_error": " | ".join(detalles_error) if detalles_error else "",
                }
            )
        else:
            # Sin credenciales: solo conectividad básica (no se puede validar login)
            recepcion_red = _sonda_post_recepcion_sin_token(url_recepcion, timeout, cookie)
            login_placeholder = {
                "ok": False,
                "http": 0,
                "latencia_ms": 0.0,
                "url": cfg["token_url"],
                "detalle": "Sin credenciales ATV en la compañía.",
                "omitido": True,
            }
            api_placeholder = {
                "ok": False,
                "http": 0,
                "latencia_ms": 0.0,
                "url": url_comprobantes,
                "detalle": "Requiere Usuario ATV y Contraseña ATV.",
                "omitido": True,
            }
            estado = "OK" if recepcion_red["ok"] else "ERROR"
            entornos.append(
                {
                    "clave": clave_modo,
                    "nombre": etiqueta,
                    "estado": estado,
                    "ultima_actualizacion": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "login_atv": login_placeholder,
                    "api_comprobantes": api_placeholder,
                    "recepcion_sin_token": recepcion_red,
                    "ultimo_error": ""
                    if recepcion_red["ok"]
                    else (recepcion_red.get("detalle") or str(recepcion_red.get("http"))),
                }
            )

    return {
        "fuente": "directo_comprobanteselectronicos_go_cr",
        "credenciales_atv_configuradas": credenciales_ok,
        "texto_aviso": texto_aviso,
        "informe_version": 2,
        "entornos": entornos,
    }


def probar_conexion_fe_compania(
    ambiente: str,
    usuario: str,
    contrasena: str,
    timeout: int = 20,
    cookie_header: str = "",
) -> dict[str, Any]:
    """
    Prueba en vivo: token OAuth2 (password grant) + recepción (sin/con Bearer) + listado comprobantes.
    No persiste el token ni lo devuelve en el diccionario de salida.
    """
    timeout = max(5, min(int(timeout or 20), 90))
    modo = "produccion" if (ambiente or "").strip().lower() == "produccion" else "staging"
    cfg = _CONFIG[modo]
    usuario = (usuario or "").strip()
    contrasena = (contrasena or "").strip()
    cookie = (cookie_header or "").strip()
    if not usuario or not contrasena:
        return {
            "ok": False,
            "oauth_token_ok": False,
            "bloqueo_red": False,
            "recepcion_alcanzable_menor_500": False,
            "resumen_codigo": "missing_credentials",
            "hint_codigo": "",
            "ambiente": modo,
            "error_codigo": "missing_credentials",
            "pasos": [],
            "html_waf_pasos": [],
        }

    token_url = cfg["token_url"]
    client_id = cfg["client_id"]
    recepcion_url = cfg["api_base"] + cfg["recepcion"]
    comprobantes_url = cfg["api_base"] + cfg["comprobantes"]

    login_atv, token_mem = _intentar_login_atv_password_grant(
        token_url, client_id, usuario, contrasena, timeout, cookie
    )
    pasos: list[dict[str, Any]] = [
        _paso_panel_desde_sonda(
            login_atv,
            key="oauth_token",
            titulo="OAuth2 access token (password grant)",
        ),
    ]

    recepcion_sin = _sonda_post_recepcion_sin_token(recepcion_url, timeout, cookie)
    pasos.append(
        _paso_panel_desde_sonda(
            recepcion_sin,
            key="recepcion_post_sin_bearer",
            titulo="Reception API — POST without Bearer (connectivity)",
            alcanzable_menor_500=bool(recepcion_sin.get("alcanzable_menor_500")),
        ),
    )

    recepcion_con: dict[str, Any] | None = None
    comprobantes: dict[str, Any] | None = None
    if token_mem:
        recepcion_con = _sonda_post_recepcion_con_bearer(
            recepcion_url, token_mem, timeout, cookie
        )
        pasos.append(
            _paso_panel_desde_sonda(
                recepcion_con,
                key="recepcion_post_con_bearer",
                titulo="Reception API — POST with Bearer",
            ),
        )
        comprobantes = _sonda_get_comprobantes_con_bearer(
            comprobantes_url, token_mem, timeout, cookie
        )
        pasos.append(
            _paso_panel_desde_sonda(
                comprobantes,
                key="comprobantes_get_bearer",
                titulo="Invoices API — GET with Bearer",
            ),
        )

    ok_general = bool(login_atv.get("ok")) and bool(recepcion_sin.get("ok"))
    if token_mem and recepcion_con is not None and comprobantes is not None:
        ok_general = ok_general and bool(recepcion_con.get("ok")) and bool(comprobantes.get("ok"))
    elif login_atv.get("ok") and not token_mem:
        ok_general = False

    oauth_token_ok = bool(login_atv.get("ok"))
    bloqueo_red = any(bool(p.get("bloqueo_red")) for p in pasos)
    recep_alcanzable = bool(recepcion_sin.get("alcanzable_menor_500"))
    html_waf_pasos = [
        {
            "key": p.get("key"),
            "titulo": p.get("titulo"),
            "http": p.get("http"),
            "url": p.get("url"),
            "html": p.get("html_waf"),
        }
        for p in pasos
        if (p.get("html_waf") or "").strip()
    ]
    hint_codigo = ""
    if oauth_token_ok and bloqueo_red:
        hint_codigo = "waf_cookie_expired" if cookie else "waf_cookie_missing"
    if oauth_token_ok and ok_general:
        resumen_codigo = "ok_all"
    elif oauth_token_ok and bloqueo_red:
        resumen_codigo = "oauth_ok_waf"
    elif oauth_token_ok:
        resumen_codigo = "oauth_ok_partial"
    elif bloqueo_red and not cookie:
        resumen_codigo = "waf_no_cookie"
    elif bloqueo_red:
        resumen_codigo = "waf_cookie_expired"
    elif recep_alcanzable and not oauth_token_ok:
        resumen_codigo = "recep_no_oauth"
    else:
        resumen_codigo = "failed_generic"

    return {
        "ok": ok_general,
        "oauth_token_ok": oauth_token_ok,
        "bloqueo_red": bloqueo_red,
        "recepcion_alcanzable_menor_500": recep_alcanzable,
        "resumen_codigo": resumen_codigo,
        "hint_codigo": hint_codigo,
        "html_waf_pasos": html_waf_pasos,
        "ambiente": modo,
        "pasos": pasos,
        "error_codigo": "" if ok_general else "checks_failed",
    }


def _aplanar_nodo_identificacion(parte: dict[str, Any]) -> dict[str, Any]:
    if not parte:
        return {}
    idn = parte.get("identificacion")
    if isinstance(idn, dict):
        salida = dict(parte)
        salida.setdefault("tipoIdentificacion", idn.get("tipo") or idn.get("tipoIdentificacion"))
        salida.setdefault("numeroIdentificacion", idn.get("numero") or idn.get("numeroIdentificacion"))
        return salida
    return parte


@dataclass
class RespuestaHacienda:
    exitoso: bool
    mensaje_hacienda: str
    estado_http: int = 0
    raw: Any = None
    texto_cuerpo_http: str = ""
    ind_estado: str = ""
    respuesta_xml_b64: str = ""


@dataclass
class ResultadoListadoComprobantes:
    exitoso: bool
    mensaje_hacienda: str
    estado_http: int
    items: list[Any]


class ItemResumenComprobante:
    """Elemento devuelto por ``listar_comprobantes`` / ``obtener_comprobante``."""

    def __init__(self, datos: dict[str, Any]) -> None:
        self.clave = str(datos.get("clave") or "")
        self.fecha = str(
            datos.get("fecha")
            or datos.get("fechaEmision")
            or datos.get("fecha_emision")
            or ""
        )
        em = datos.get("emisor")
        re = datos.get("receptor")
        self.emisor = _aplanar_nodo_identificacion(em) if isinstance(em, dict) else {}
        self.receptor = _aplanar_nodo_identificacion(re) if isinstance(re, dict) else {}


class HaciendaClient:
    def __init__(
        self,
        usuario: str,
        contrasena: str,
        ambiente: str,
        timeout: int = 30,
        cookie_header: str | None = None,
    ) -> None:
        self.usuario = usuario or ""
        self.contrasena = contrasena or ""
        self._cookie_header = (cookie_header or "").strip()
        modo = (ambiente or "staging").lower()
        if modo not in _CONFIG:
            _log.warning("Ambiente Hacienda desconocido %r; se usa staging.", ambiente)
            modo = "staging"
        self._modo = modo
        self._cfg = _CONFIG[modo]
        self.timeout = int(timeout or 30)
        self._token: str | None = None

    def _obtener_token(self) -> str | None:
        datos = {
            "grant_type": "password",
            "client_id": self._cfg["client_id"],
            "username": self.usuario,
            "password": self.contrasena,
        }
        try:
            resp = requests.post(
                self._cfg["token_url"],
                data=datos,
                timeout=self.timeout,
                headers=_cabeceras_http_hacienda(
                    cookie_header=self._cookie_header,
                    **{"Content-Type": "application/x-www-form-urlencoded"},
                ),
            )
        except requests.RequestException as exc:
            _log.error("Error obteniendo token Hacienda: %s", exc)
            return None
        if resp.status_code != 200:
            _log.error("Token Hacienda HTTP %s: %s", resp.status_code, resp.text[:500])
            return None
        try:
            cuerpo = resp.json()
        except ValueError:
            return None
        self._token = cuerpo.get("access_token")
        return self._token

    def _cabeceras(self) -> dict[str, str]:
        if not self._token:
            self._obtener_token()
        return _cabeceras_http_hacienda(
            cookie_header=self._cookie_header,
            **{
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
            },
        )

    def enviar(
        self,
        *,
        clave: str,
        fecha_emision: str,
        emisor_cedula_tipo: str,
        emisor_cedula_numero: str,
        receptor_cedula_tipo: str,
        receptor_cedula_numero: str,
        xml_b64: str,
        move_factura: Any | None = None,
        xml_texto_envio_hacienda: str | bytes | None = None,
    ) -> RespuestaHacienda:
        """Envía el comprobante. Si ``move_factura`` y ``xml_texto_envio_hacienda`` se informan,
        se guarda el XML de envío en la factura; la respuesta se guarda al terminar la petición.
        """
        self._l10n_cr_fe_registrar_xml_envio_en_move(move_factura, xml_texto_envio_hacienda)
        url = self._cfg["api_base"] + self._cfg["recepcion"]
        cuerpo = {
            "clave": clave,
            "fecha": fecha_emision,
            "emisor": {
                "tipoIdentificacion": (emisor_cedula_tipo or "02").strip()[:2],
                "numeroIdentificacion": numero_identificacion_para_comprobante(
                    emisor_cedula_numero, emisor_cedula_tipo
                ),
            },
            "receptor": {
                "tipoIdentificacion": (receptor_cedula_tipo or "02").strip()[:2],
                "numeroIdentificacion": numero_identificacion_para_comprobante(
                    receptor_cedula_numero, receptor_cedula_tipo
                ),
            },
            "comprobanteXml": xml_b64,
        }
        try:
            resp = requests.post(
                url,
                json=cuerpo,
                headers=self._cabeceras(),
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            resultado = RespuestaHacienda(False, str(exc), estado_http=0)
            self._l10n_cr_fe_registrar_respuesta_en_move(move_factura, resultado)
            return resultado
        if resp.status_code in (401, 403):
            self._token = None
            try:
                resp = requests.post(
                    url,
                    json=cuerpo,
                    headers=self._cabeceras(),
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                resultado = RespuestaHacienda(False, str(exc), estado_http=0)
                self._l10n_cr_fe_registrar_respuesta_en_move(move_factura, resultado)
                return resultado
        resultado = self._interpretar_recepcion(resp)
        self._l10n_cr_fe_registrar_respuesta_en_move(move_factura, resultado)
        return resultado

    @staticmethod
    def _l10n_cr_fe_registrar_xml_envio_en_move(move_factura: Any, xml_texto: str | bytes | None) -> None:
        if move_factura is None or xml_texto is None:
            return
        guardar = getattr(move_factura, "l10n_cr_fe_guardar_xml_envio", None)
        if callable(guardar):
            guardar(xml_texto)

    @staticmethod
    def _l10n_cr_fe_registrar_respuesta_en_move(move_factura: Any, respuesta: RespuestaHacienda) -> None:
        if move_factura is None:
            return
        aplicar = getattr(move_factura, "l10n_cr_fe_aplicar_respuesta_tras_envio_hacienda", None)
        if callable(aplicar):
            aplicar(respuesta)

    def _interpretar_recepcion(self, resp: requests.Response) -> RespuestaHacienda:
        texto = (resp.text or "")[:2000]
        exitoso = resp.status_code in (200, 201, 202)
        mensaje = texto
        datos = None
        ind_estado = ""
        respuesta_xml_b64 = ""
        try:
            datos = resp.json()
            mensaje = str(
                datos.get("message")
                or datos.get("mensaje")
                or datos.get("error")
                or datos.get("descripcion")
                or texto
            )
            ind_estado = normalizar_ind_estado_hacienda(
                str(datos.get("ind-estado") or datos.get("indEstado") or "")
            )
            respuesta_xml_b64 = str(
                datos.get("respuesta-xml") or datos.get("respuestaXml") or ""
            ).strip()
            if ind_estado == "rechazado":
                exitoso = False
            elif ind_estado in ("recibido", "procesando", "aceptado"):
                exitoso = resp.status_code in (200, 201, 202)
            if "status" in datos:
                st = str(datos["status"]).lower()
                if st in ("rechazado", "error", "fail"):
                    exitoso = False
        except ValueError:
            datos = None
        if resp.status_code >= 400:
            exitoso = False
        if ind_estado and not mensaje.strip():
            mensaje = etiqueta_ind_estado_hacienda(ind_estado)
        elif ind_estado:
            mensaje = f"{etiqueta_ind_estado_hacienda(ind_estado)} — {mensaje}".strip(" —")
        texto_completo = (resp.text or "")[:200000]
        return RespuestaHacienda(
            exitoso,
            mensaje,
            estado_http=resp.status_code,
            raw=datos,
            texto_cuerpo_http=texto_completo,
            ind_estado=ind_estado,
            respuesta_xml_b64=respuesta_xml_b64,
        )

    def consultar_recepcion(self, clave: str) -> RespuestaHacienda:
        """GET /recepcion/{clave}: estado de procesamiento (procesando, aceptado, rechazado)."""
        clave_limpia = (clave or "").strip()
        if not clave_limpia:
            return RespuestaHacienda(False, "Clave vacía", estado_http=0, ind_estado="error_hacienda")
        url = f"{self._cfg['api_base']}{self._cfg['recepcion']}/{clave_limpia}"
        try:
            resp = requests.get(
                url,
                headers=self._cabeceras(),
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            return RespuestaHacienda(
                False,
                str(exc),
                estado_http=0,
                ind_estado="sin_conexion",
            )
        if resp.status_code in (401, 403):
            self._token = None
            try:
                resp = requests.get(
                    url,
                    headers=self._cabeceras(),
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                return RespuestaHacienda(
                    False,
                    str(exc),
                    estado_http=0,
                    ind_estado="sin_conexion",
                )
        if resp.status_code == 404:
            return RespuestaHacienda(
                False,
                "Comprobante no encontrado en recepción",
                estado_http=404,
                ind_estado="no_encontrado",
            )
        return self._interpretar_recepcion(resp)

    def listar_comprobantes(
        self,
        *,
        offset: int = 0,
        limit: int = 50,
        receptor: str | None = None,
    ) -> ResultadoListadoComprobantes:
        url = self._cfg["api_base"] + self._cfg["comprobantes"]
        params: dict[str, Any] = {"offset": offset, "limit": limit}
        if receptor:
            params["receptor"] = receptor
        try:
            resp = requests.get(
                url,
                params=params,
                headers=self._cabeceras(),
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            return ResultadoListadoComprobantes(False, str(exc), 0, [])
        if resp.status_code in (401, 403):
            self._token = None
            try:
                resp = requests.get(
                    url,
                    params=params,
                    headers=self._cabeceras(),
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                return ResultadoListadoComprobantes(False, str(exc), 0, [])
        return self._interpretar_listado(resp)

    def _interpretar_listado(self, resp: requests.Response) -> ResultadoListadoComprobantes:
        if resp.status_code >= 400:
            return ResultadoListadoComprobantes(
                False,
                (resp.text or "")[:2000],
                resp.status_code,
                [],
            )
        try:
            datos = resp.json()
        except ValueError:
            return ResultadoListadoComprobantes(
                False,
                "Respuesta no JSON de /comprobantes",
                resp.status_code,
                [],
            )
        lista = self._extraer_lista(datos)
        items = [ItemResumenComprobante(x) for x in lista if isinstance(x, dict)]
        return ResultadoListadoComprobantes(True, "", resp.status_code, items)

    @staticmethod
    def _extraer_lista(payload: Any) -> list[Any]:
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for clave in ("comprobantes", "respuesta", "data", "result", "items"):
                valor = payload.get(clave)
                if isinstance(valor, list):
                    return valor
        return []

    def obtener_comprobante(self, clave: str) -> ItemResumenComprobante | None:
        clave_limpia = (clave or "").strip()
        if not clave_limpia:
            return None
        url = f"{self._cfg['api_base']}{self._cfg['comprobantes']}/{clave_limpia}"
        try:
            resp = requests.get(
                url,
                headers=self._cabeceras(),
                timeout=self.timeout,
            )
        except requests.RequestException:
            return None
        if resp.status_code in (401, 403):
            self._token = None
            try:
                resp = requests.get(
                    url,
                    headers=self._cabeceras(),
                    timeout=self.timeout,
                )
            except requests.RequestException:
                return None
        if resp.status_code >= 400:
            return None
        try:
            datos = resp.json()
        except ValueError:
            return None
        if not isinstance(datos, dict):
            return None
        return ItemResumenComprobante(datos)
