#!/usr/bin/env bash
# Sincroniza fuentes hacia el clon de GitHub (ejecutar en el servidor).
set -euo pipefail
HOME_AE360="${HOME_AE360:-/home/ae360}"
VALLEY="${VALLEY:-/opt/1panel/apps/valley-odoo/data/addons}"
REPO="${REPO:-/root/ae360_20}"

MODULES=(
  ae360 ae360_kernel ae360_fe ae360_fe_reception
  ae360_license ae360_license_server
  ae360_print ae360_print_client ae360_print_client_dotnet
)
# Añadir aquí más módulos cuando existan con __manifest__.py en $HOME_AE360

for m in "${MODULES[@]}"; do
  if [[ -d "$HOME_AE360/$m" ]]; then
    rsync -a --delete \
      --exclude '__pycache__' --exclude '*.pyc' \
      --exclude 'security/ir.access.csv' \
      --exclude 'security/ae360_impresora_security.xml' \
      "$HOME_AE360/$m/" "$REPO/$m/"
  fi
done

for m in ae360_kernel ae360 ae360_fe ae360_fe_reception; do
  if [[ -d "$VALLEY/$m" ]]; then
    rsync -a --delete \
      --exclude '__pycache__' --exclude '*.pyc' \
      "$VALLEY/$m/" "$REPO/$m/"
  fi
done

echo "Listo. Revisa cambios: cd $REPO && git status"