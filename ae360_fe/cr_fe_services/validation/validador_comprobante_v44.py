# -*- coding: utf-8 -*-
"""
Punto de entrada único para validaciones de reglas de negocio Hacienda CR v4.4.

Llama a todos los validadores de la nota técnica en el orden en que aparecen
en la tabla de campos. Agregar nuevas secciones aquí sin tocar xsd_validator.py.

Matriz de cobertura (PDF tabulado v4.4, pp. 18–64)
======================================================================
Leyenda condiciones Hacienda: 1=obligatorio, 2=opcional, 3=opcional con reglas,
4=no aplica. Estado: OK=validador dedicado, N/A=cubierto por XSD solamente.

| Página / bloque | Módulo | FE | FEE | FEC | TE | NC | ND | REP |
|-----------------|--------|----|-----|-----|----|----|----|-----|
| pp.18–22 Encabezado (Clave, ProveedorSistemas, CodigoActividad*) | validacion_encabezado_hacienda_cr | OK | OK | OK | OK | OK | OK | OK |
| Consecutivo | validacion_consecutivo_hacienda_cr | OK | OK | OK | OK | OK | OK | OK |
| FechaEmision | validacion_fecha_emision_hacienda_cr | OK | OK | OK | OK | OK | OK | OK |
| pp.19–20 Emisor | validacion_emisor_hacienda_cr | OK | OK | OK | OK | OK | OK | OK |
| Emisor/Ubicacion | validacion_ubicacion_emisor_hacienda_cr | OK | OK | OK | OK | OK | OK | OK |
| Emisor contacto | validacion_contacto_emisor_hacienda_cr | OK | OK | OK | OK | OK | OK | OK |
| pp.22–23 Receptor (Nombre, Identificacion, NombreComercial) | validacion_receptor_hacienda_cr | OK | OK | OK | OK | OK | OK | OK |
| Receptor/Ubicacion (nota 14) | validacion_ubicacion_receptor_hacienda_cr | OK | N/A | OK | OK | OK | OK | OK |
| Receptor contacto (CorreoElectronico p.24) | validacion_contacto_receptor_hacienda_cr | OK | OK | OK | OK | OK | OK | OK |
| p.24 CondicionVenta (nota 5) | validacion_condicion_venta_hacienda_cr | OK | OK | OK | OK | OK | OK | N/A |
| OtrosCargos (nota 16) | validacion_otros_cargos_nota_16_hacienda_cr | OK | OK | OK | OK | OK | OK | N/A |
| p.26 DetalleServicio | validacion_detalle_servicio_hacienda_cr | OK | OK | OK | OK | OK | OK | OK |
| p.27 Cantidad/Unidad/CodigoComercial | validacion_linea_detalle_campos_producto | OK | OK | OK | OK | OK | OK | OK |
| p.28 TipoTransaccion/VIN/Medicamento | validacion_linea_detalle_p28 | OK | N/A | OK | OK* | OK | OK | N/A |
| p.29 FormaFarmaceutica/Surtido | validacion_linea_detalle_p29 + p30 | OK | N/A | OK | OK | OK | OK | N/A |
| pp.35–36 Precio/Descuento/SubTotal | validacion_linea_detalle_pp35_pp36 | OK | OK | OK | OK | OK | OK | simpl. |
| pp.37–42 BaseImponible/Impuesto | validacion_linea_detalle_pp37_40 | OK | OK | OK | OK | OK | OK | simpl. |
| pp.45–47 Exoneracion/ImpuestoNeto/MTL | validacion_linea_detalle_pp45_47 | OK | OK* | OK | OK | OK | OK | neto |
| ResumenFactura/MedioPago/Desglose | validacion_resumen_factura_hacienda_cr | OK | OK | OK | OK | OK | OK | OK |
| InformacionReferencia Notas 9/10 | validacion_informacion_referencia_hacienda_cr | opt | opt | OK | opt | OK | OK | OK |
| p.59 Otros (uso comercial) | validacion_otros_hacienda_cr | OK | OK | OK | OK | OK | OK | N/A |
| pp.60–64 Signature + Mensajes | XSD v4.4 (MensajeReceptor/MensajeHacienda) | XSD | XSD | XSD | XSD | XSD | XSD | XSD |

Notas transversales (auditoría fase 0):
- TE: «Receptor» cond 2 (omitir nodo para consumidor final); «Identificacion/Tipo» 06 prohibido (-409).
  «TipoTransaccion» cond 4 en p.28; ubicación receptor cond 3.
- FEE/REP: líneas simplificadas — pp35–47 no exigen Exoneracion; REP solo coherencia neto/MTL.
- Nota 9: códigos 08/09 en NC/ND relajan CABYS surtido (contexto_validacion_fe_v44 +
  validacion_linea_detalle_p29). Duplicación Odoo: account.move._l10n_cr_fe_validar_informacion_referencia_nc_nd
  valida datos de negocio antes de emitir; validacion_informacion_referencia valida XML.
- Receptor tipo 05 + CondicionVenta 12 + InformacionReferencia: validacion_receptor_hacienda_cr (existencia).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .contexto_validacion_fe_v44 import (
    ContextoValidacionFeV44,
    asignar_contexto_validacion_fe_v44,
    restablecer_contexto_validacion_fe_v44,
)
from ._base_validacion_hacienda_cr import mapeo_raiz_a_tipo_documento
from .validacion_condicion_venta_hacienda_cr import aplicar_validacion_condicion_venta_v44
from .validacion_consecutivo_hacienda_cr import aplicar_validacion_consecutivo_v44
from .validacion_contacto_emisor_hacienda_cr import aplicar_validacion_contacto_emisor_v44
from .validacion_contacto_receptor_hacienda_cr import aplicar_validacion_contacto_receptor_v44
from .validacion_otros_cargos_nota_16_hacienda_cr import aplicar_validacion_otros_cargos_nota_16_v44
from .validacion_otros_hacienda_cr import aplicar_validacion_otros_v44
from .validacion_detalle_servicio_hacienda_cr import aplicar_validacion_detalle_servicio_v44
from .validacion_informacion_referencia_hacienda_cr import aplicar_validacion_informacion_referencia_v44
from .validacion_linea_detalle_campos_producto_hacienda_cr import (
    aplicar_validacion_linea_detalle_campos_producto_v44,
)
from .validacion_linea_detalle_p28_hacienda_cr import aplicar_validacion_linea_detalle_p28_hacienda_v44
from .validacion_linea_detalle_p29_hacienda_cr import aplicar_validacion_linea_detalle_p29_hacienda_v44
from .validacion_linea_detalle_pp35_pp36_hacienda_cr import aplicar_validacion_linea_detalle_pp35_pp36_hacienda_v44
from .validacion_linea_detalle_pp37_40_hacienda_cr import aplicar_validacion_linea_detalle_pp37_40_hacienda_v44
from .validacion_linea_detalle_pp45_47_hacienda_cr import aplicar_validacion_linea_detalle_pp45_47_hacienda_v44
from .validacion_emisor_hacienda_cr import aplicar_validacion_emisor_v44
from .validacion_encabezado_hacienda_cr import aplicar_validacion_encabezado_tabla_v44
from .validacion_fecha_emision_hacienda_cr import aplicar_validacion_fecha_emision_v44
from .validacion_receptor_hacienda_cr import aplicar_validacion_receptor_v44
from .validacion_resumen_factura_hacienda_cr import aplicar_validacion_resumen_factura_v44
from .validacion_ubicacion_emisor_hacienda_cr import aplicar_validacion_ubicacion_emisor_v44
from .validacion_ubicacion_receptor_hacienda_cr import aplicar_validacion_ubicacion_receptor_v44

if TYPE_CHECKING:
    from lxml.etree import _Element

raices_validacion_comprobante_v44: frozenset[str] = frozenset(mapeo_raiz_a_tipo_documento.keys())


def aplicar_todas_validaciones_hacienda_v44(
    raiz: _Element,
    contexto: ContextoValidacionFeV44,
) -> None:
    """
    Ejecuta todos los validadores de reglas de negocio Hacienda v4.4 en orden.

    ``contexto`` debe construirse en Odoo (p. ej. ``ae360.fe.validacion.contexto``) para
    reglas que dependen de catálogo CABYS / forma farmacéutica (Opción A).

    Orden de la tabla de campos (nota técnica; referencias de página al PDF tabulado v4.4):
    1. Encabezado: Clave, ProveedorSistemas, CodigoActividad (pp. 18–22)
    2. NumeroConsecutivo
    3. FechaEmision
    4. Emisor: Nombre, Identificacion/Tipo+Numero, RegistroFiscal8707, NombreComercial
    5. Emisor/Ubicacion: Provincia, Canton, Distrito, Barrio, OtrasSenas
    6. Emisor: OtrasSenasExtranjero, Telefono, CorreoElectronico
    7. Receptor: Nombre, Identificacion/Tipo+Numero, NombreComercial (CorreoElectronico → contacto p.24)
    8. Receptor/Ubicacion: Provincia, Canton, Distrito, Barrio, OtrasSenas (nota 14)
    9. Receptor contacto: OtrasSenasExtranjero, Telefono, CorreoElectronico
    10. CondicionVenta (nota 5)
    10b. OtrosCargos / TipoDocumentoOC (nota 16)
    11. DetalleServicio / LineaDetalle (anexo p. 26)
    12. Línea de detalle: Cantidad, UnidadMedida, CodigoComercial (anexo p. 27)
    13. Línea de detalle: TipoTransaccion … RegistroMedicamento (anexo p. 28)
    14. Línea de detalle: FormaFarmaceutica, DetalleSurtido, CodigoCABYSSurtido (anexo p. 29)
    15. Componente surtido: cantidad, unidad Nota 15, detalle, precio, monto, descuentos (anexo p. 30);
        subtotal, base, IVA fábrica Nota 21, ImpuestoSurtido Notas 8 y 8.1 (anexo pp. 31–34)
    16. Línea de detalle: PrecioUnitario, MontoTotal, Descuento (Nota 20), SubTotal, IVACobradoFabrica (Nota 21; anexo pp. 35–36)
    17. Línea de detalle: BaseImponible, Impuesto (Notas 8, 8.1), datos de impuestos específicos (anexo pp. 37–40)
    18. Línea de detalle: «Exoneracion», «ImpuestoAsumidoEmisorFabrica», «ImpuestoNeto», «MontoTotalLinea» (anexo pp. 45–47)
    19. ResumenFactura: CodigoTipoMoneda, totales, TotalDesgloseImpuesto, MedioPago (Nota 11), TotalComprobante
    20. InformacionReferencia (Notas 9/10)
    21. Otros (uso comercial, no tributario)
    """
    token = asignar_contexto_validacion_fe_v44(contexto)
    try:
        _aplicar_cadena_validadores_v44(raiz)
    finally:
        restablecer_contexto_validacion_fe_v44(token)


def _aplicar_cadena_validadores_v44(raiz: _Element) -> None:
    aplicar_validacion_encabezado_tabla_v44(raiz)
    aplicar_validacion_consecutivo_v44(raiz)
    aplicar_validacion_fecha_emision_v44(raiz)
    aplicar_validacion_emisor_v44(raiz)
    aplicar_validacion_ubicacion_emisor_v44(raiz)
    aplicar_validacion_contacto_emisor_v44(raiz)
    aplicar_validacion_receptor_v44(raiz)
    aplicar_validacion_ubicacion_receptor_v44(raiz)
    aplicar_validacion_contacto_receptor_v44(raiz)
    aplicar_validacion_condicion_venta_v44(raiz)
    aplicar_validacion_otros_cargos_nota_16_v44(raiz)
    aplicar_validacion_detalle_servicio_v44(raiz)
    aplicar_validacion_linea_detalle_campos_producto_v44(raiz)
    aplicar_validacion_linea_detalle_p28_hacienda_v44(raiz)
    aplicar_validacion_linea_detalle_p29_hacienda_v44(raiz)
    aplicar_validacion_linea_detalle_pp35_pp36_hacienda_v44(raiz)
    aplicar_validacion_linea_detalle_pp37_40_hacienda_v44(raiz)
    aplicar_validacion_linea_detalle_pp45_47_hacienda_v44(raiz)
    aplicar_validacion_resumen_factura_v44(raiz)
    aplicar_validacion_informacion_referencia_v44(raiz)
    aplicar_validacion_otros_v44(raiz)
