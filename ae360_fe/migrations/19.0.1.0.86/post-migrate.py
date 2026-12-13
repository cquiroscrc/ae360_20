# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
  """Quita Marca/Costo/Ubicación/Descuento del name en líneas de factura (ya van en columnas)."""
  env = api.Environment(cr, SUPERUSER_ID, {})
  MoveLine = env["account.move.line"]
  lines = MoveLine.search(
      [
          ("display_type", "=", "product"),
          ("move_id.move_type", "in", ("out_invoice", "out_refund", "out_receipt")),
          ("move_id.state", "=", "draft"),
          ("product_id", "!=", False),
      ]
  )
  to_clean = lines.filtered(
      lambda line: (
          line.journal_id.type == "sale"
          and line._ae360_is_auto_product_description(line.name, line.product_id)
      )
  )
  for line in to_clean:
      display = line._ae360_sale_product_display_name(line)
      if line.name != display:
          cr.execute(
              "UPDATE account_move_line SET name = %s WHERE id = %s",
              (display, line.id),
          )
