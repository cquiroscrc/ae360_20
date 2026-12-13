# -*- coding: utf-8 -*-
"""Mantiene el intérprete del venv tras autoreload (dev_mode=reload).

Odoo 19 _reexec() puede relanzar el proceso como ``python3 odoo-bin`` usando
el Python del sistema; openpyxl y otras deps del venv dejan de estar visibles
para el usuario ``odoo`` y el registro falla al cargar base_accounting_kit.
"""
import logging
import os

_logger = logging.getLogger(__name__)

_VENV_PYTHON_DEFAULT = "/opt/odoo/venv/bin/python3"


def patch_odoo_reexec_for_venv():
    try:
        import odoo.service.server as server_mod
    except ImportError:
        return

    if getattr(server_mod, "_ae360_patched_reexec_for_venv", False):
        return

    original_reexec = server_mod._reexec
    venv_python = os.environ.get("AE360_ODOO_PYTHON", _VENV_PYTHON_DEFAULT)

    def _reexec_with_venv(updated_modules=None):
        import sys

        if os.path.isfile(venv_python):
            sys.executable = venv_python
        return original_reexec(updated_modules)

    server_mod._reexec = _reexec_with_venv
    server_mod._ae360_patched_reexec_for_venv = True
    _logger.info(
        "ae360_kernel: autoreload usará Python del venv (%s).",
        venv_python if os.path.isfile(venv_python) else "desconocido",
    )
