# AE360 para Odoo 20

Addons **AE360** adaptados a la serie **20.0** (proyecto Valley / demo `valley.ae360.pro`).

## Compatibilidad

**Solo Odoo 20.** Los manifiestos usan la serie `20.0.x.x` y el código asume APIs de Odoo 20 (por ejemplo Owl 3 en el frontend, `ir.access.csv`, cambios en `account.move`).

No instalar en Odoo 19, 18 ni versiones anteriores: puede fallar la carga de módulos o el cliente web sin parches adicionales.

## Que otra IA o desarrollador modifique este repo

1. **Dar acceso**: en GitHub, invitar como *Collaborator* a la cuenta que usará la otra IA, **o** pedir un *fork* y pull requests.
2. **Indicar el remoto**: `https://github.com/cquiroscrc/ae360_20` y que trabajen en una rama (`feat/…`), no directamente en `main` si hay revisión.
3. **Contexto mínimo en el prompt**: solo Odoo 20, módulos en la raíz del repo, sin subir secretos.

Detalle del flujo (fork, PR, agentes): [CONTRIBUTING.md](CONTRIBUTING.md).

## Módulos

Cada carpeta en la raíz del repo es un addon de Odoo (o cliente asociado).

| Directorio | Descripción |
|------------|-------------|
| `ae360_kernel` | Políticas base (ocultar componentes internos en Apps). |
| `ae360` | Instalador y panel de configuración AE360. |
| `ae360_fe` | Facturación electrónica Costa Rica. |
| `ae360_fe_reception` | Recepción de comprobantes FE. |
| `ae360_fe_pos` | FE en punto de venta. |
| `ae360_cash_register` | Caja registradora AE360. |
| `ae360_print` / `ae360_print_client` | Impresión local y agente cliente. |
| `ae360_print_client_dotnet` | Cliente de impresión .NET (Avalonia). |
| `ae360_product_image_admin` | Administrador de imágenes de producto. |
| `ae360_simple_expense` | Gastos simples. |
| `ae360_license` / `ae360_license_server` | Licenciamiento (cliente y servidor). |

En despliegues **Odoo 20**, los cuatro módulos FE/kernel/ae360/recepción que están en Valley llevan manifiesto `20.0.*`; el resto puede seguir en serie `19.0` hasta completar el porte — revisar `__manifest__.py` antes de instalar.

## Instalación

1. Clonar este repositorio en la ruta de **extra-addons** de Odoo (por ejemplo `addons/` o `data/addons/`).
2. Reiniciar Odoo y actualizar la lista de aplicaciones.
3. Instalar en orden: `ae360_kernel` (auto), `ae360`, luego `ae360_fe` y `ae360_fe_reception` según necesidad.

## Dependencias Python (contenedor / venv)

Para FE, según despliegue: `signxml`, `pdfplumber`; versiones de `cryptography` / `pyOpenSSL` compatibles con el resto de Odoo (mail).

## Licencia

LGPL-3 (ver manifiestos de cada módulo).