# AE360 para Odoo 20

Addons **AE360** adaptados a la serie **20.0** (proyecto Valley / demo `valley.ae360.pro`).

## Compatibilidad

**Solo Odoo 20.** Los manifiestos usan la serie `20.0.x.x` y el código asume APIs de Odoo 20 (por ejemplo Owl 3 en el frontend, `ir.access.csv`, cambios en `account.move`).

No instalar en Odoo 19, 18 ni versiones anteriores: puede fallar la carga de módulos o el cliente web sin parches adicionales.

## Módulos

| Directorio | Descripción |
|------------|-------------|
| `ae360_kernel` | Políticas base (ocultar componentes internos en Apps). |
| `ae360` | Instalador y panel de configuración AE360. |
| `ae360_fe` | Facturación electrónica Costa Rica. |
| `ae360_fe_reception` | Recepción de comprobantes FE. |

## Instalación

1. Clonar este repositorio en la ruta de **extra-addons** de Odoo (por ejemplo `addons/` o `data/addons/`).
2. Reiniciar Odoo y actualizar la lista de aplicaciones.
3. Instalar en orden: `ae360_kernel` (auto), `ae360`, luego `ae360_fe` y `ae360_fe_reception` según necesidad.

## Dependencias Python (contenedor / venv)

Para FE, según despliegue: `signxml`, `pdfplumber`; versiones de `cryptography` / `pyOpenSSL` compatibles con el resto de Odoo (mail).

## Licencia

LGPL-3 (ver manifiestos de cada módulo).