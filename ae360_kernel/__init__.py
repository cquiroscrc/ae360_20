# -*- coding: utf-8 -*-
from . import models
from .odoo_autoreload_venv import patch_odoo_reexec_for_venv

patch_odoo_reexec_for_venv()

