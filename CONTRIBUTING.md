# Desarrollo colaborativo (humanos o IA)

Este repositorio está pensado para **Odoo 20 únicamente** (ver README).

## Cómo trabaja un colaborador externo (otra IA u otra persona)

### Opción A — Acceso de escritura (recomendada para equipos de confianza)

1. El dueño del repo (`cquiroscrc`) añade en GitHub: **Settings → Collaborators** → invitar la cuenta que use la otra IA o el desarrollador.
2. Clonar y crear rama:
   ```bash
   git clone https://github.com/cquiroscrc/ae360_20.git
   cd ae360_20
   git checkout -b feat/descripcion-corta
   ```
3. Commits con mensajes claros; push y **Pull Request** hacia `main`.
4. Revisar en Valley u otra BD Odoo 20 antes de fusionar.

### Opción B — Fork (sin dar acceso al repo original)

1. **Fork** del repo en la cuenta del colaborador.
2. Cambios en el fork → **Pull Request** desde el fork hacia `cquiroscrc/ae360_20:main`.

### Opción C — Agente de código (Cursor, etc.)

En el prompt del agente, indicar siempre:

```text
Repositorio: https://github.com/cquiroscrc/ae360_20
Rama base: main
Crear rama: feat/<tarea>
Solo Odoo 20 — no bajar serie de manifiestos.
Al terminar: push de la rama y abrir PR (o entregar diff).
No commitear secretos (.env, credenciales, .p12).
```

El agente necesita **GitHub conectado** a la cuenta que tenga permiso de push (colaborador) o debe trabajar en **fork + PR**.

## Convenciones

| Tema | Criterio |
|------|-----------|
| Versión Odoo | Manifiestos en serie `20.0.x.x` |
| Ramas | `feat/…`, `fix/…`, `docs/…` |
| Commits | Español o inglés; qué y por qué en una línea |
| Seguridad | Nunca API keys, contraseñas ATV, certificados |

## Probar localmente

1. Copiar módulos a **extra-addons** de Odoo 20.
2. Actualizar lista de apps e instalar/actualizar módulos afectados.
3. Para FE: recarga forzada del navegador tras cambios en `static/`.

## Integración con Valley (referencia)

Copia desde el servidor de demo, si aplica:

```bash
rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' \
  /ruta/extra-addons/MODULO/ ./MODULO/
```

Luego commit en esta repo, no al revés sin revisar.