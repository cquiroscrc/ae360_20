# -*- coding: utf-8 -*-

from . import ir_config_parameter

# ── Catalog data (Hacienda normative tables) ──
from . import l10n_cr_cabys_catalog
from . import l10n_cr_ciiu_correspondencia
from . import l10n_cr_ubicacion
from . import l10n_cr_forma_farmaceutica
from . import l10n_cr_catalogo_familia_fe
from . import l10n_cr_codigo_catalogo_fe
from . import l10n_cr_tipo_transaccion_fe
from . import l10n_cr_unidad_medida_fe
from . import l10n_cr_tipo_codigo_comercial_fe
from . import l10n_cr_tipo_documento_otros_cargos_fe

# ── Catalog health & sync ──
from . import ae360_fe_catalogos_estado
from . import ae360_fe_hacienda_sync
from . import ae360_fe_validacion_contexto

# ── Dashboard / config panel ──
from . import res_company
from . import res_config_settings
from . import l10n_cr_fe_sucursal
from . import ae360_fe_config_panel

# ── Master data extensions ──
from . import res_partner
from . import product_template
from . import product_product
from . import account_tax

# ── FE emission lifecycle ──
from . import account_move
from . import account_move_send
from . import account_move_line

# ── Infrastructure / repair ──
from . import ir_http
from . import ir_ui_view
from . import ir_ui_menu
from . import fe_reception_cron_bridge
