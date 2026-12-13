# -*- coding: utf-8 -*-
"""
Hacienda CR electronic invoice v4.4 — «LineaDetalle» pricing, discounts, subtotal, factory VAT.

Annex PDF tabulated v4.4: pp. 35–36 (PrecioUnitario, MontoTotal, Descuento chain, SubTotal,
IVACobradoFabrica). Note 20 discount codes and Note 21 factory VAT codes use shared catalogs.

Note 9: on NC/ND, «InformacionReferencia/Codigo» 09 or 10 means the «Descuento» node is not required; omission is already allowed here (only present blocks are validated).
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import TYPE_CHECKING

from odoo import _

from .catalogos_fe_hacienda_cr import (
    CODIGOS_DESCUENTO_NOTA_20_FE_CR,
    CODIGOS_IVA_COBRADO_FABRICA_NOTA_21_FE_CR,
)
from ._base_validacion_hacienda_cr import (
    ErrorValidacionReglasHacienda,
    _hijos_directos_por_nombre,
    _hijos_directos_texto,
)
from .validacion_detalle_servicio_hacienda_cr import listar_lineas_detalle_servicio_por_raiz
from .validacion_linea_detalle_campos_producto_hacienda_cr import (
    _contar_digitos_enteros_y_decimales,
    _linea_declara_surtido,
)

if TYPE_CHECKING:
    from lxml.etree import _Element

_MAX_DISCOUNT_BLOCKS = 5
_MAX_INTEGER_DIGITS_MONEY = 13
_MAX_FRACTION_DIGITS_MONEY = 5
_MIN_LEN_CODIGO_DESCUENTO_OTRO = 5
_MAX_LEN_CODIGO_DESCUENTO_OTRO = 100
_MIN_LEN_NATURALEZA_DESCUENTO = 3
_MAX_LEN_NATURALEZA_DESCUENTO = 80

_MONEY_TOLERANCE = Decimal("0.00002")
_DISCOUNT_CODES_ROYALTY_OR_BONUS = frozenset({"01", "03"})


def _line_path(doc_type: str, line_index: int) -> str:
    return f"[{doc_type}] «DetalleServicio/LineaDetalle[{line_index}]»"


def _parse_decimal_money(
    raw: str,
    field_name: str,
    doc_type: str,
    line_index: int,
    *,
    required: bool,
    annex_ref: str,
) -> Decimal | None:
    text = (raw or "").strip()
    path = _line_path(doc_type, line_index)
    if not text:
        if required:
            raise ErrorValidacionReglasHacienda(
                _("%(path)s/«%(field)s» is required (%(ref)s).")
                % {"path": path, "field": field_name, "ref": annex_ref}
            )
        return None
    try:
        value = Decimal(text.replace(",", "."))
    except InvalidOperation as exc:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«%(field)s» is not a valid decimal (%(ref)s).")
            % {"path": path, "field": field_name, "ref": annex_ref}
        ) from exc
    if not value.is_finite():
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«%(field)s» must be a finite number (%(ref)s).")
            % {"path": path, "field": field_name, "ref": annex_ref}
        )
    return value


def _assert_money_scale(
    value: Decimal,
    field_name: str,
    doc_type: str,
    line_index: int,
) -> None:
    integers, fraction = _contar_digitos_enteros_y_decimales(value)
    if integers > _MAX_INTEGER_DIGITS_MONEY or fraction > _MAX_FRACTION_DIGITS_MONEY:
        path = _line_path(doc_type, line_index)
        raise ErrorValidacionReglasHacienda(
            _(
                "%(path)s/«%(field)s» exceeds %(mi)s integer digits and %(mf)s decimals (XSD / annex p. 35)."
            )
            % {
                "path": path,
                "field": field_name,
                "mi": _MAX_INTEGER_DIGITS_MONEY,
                "mf": _MAX_FRACTION_DIGITS_MONEY,
            }
        )


def _money_close(a: Decimal, b: Decimal) -> bool:
    return (a - b).copy_abs() <= _MONEY_TOLERANCE


def _line_allows_zero_unit_price_for_surtido(line: _Element) -> bool:
    """
    Annex p. 35: unit price may be zero when assortment breakdown is used and includes
    royalties or bonuses (Nota 20 codes 01 / 03 on a surtido discount).
    """
    if not _linea_declara_surtido(line):
        return False
    for block in _hijos_directos_por_nombre(line, "DetalleSurtido"):
        for surtido_line in _hijos_directos_por_nombre(block, "LineaDetalleSurtido"):
            fields = _hijos_directos_texto(surtido_line)
            discount_code = (fields.get("CodigoDescuentoSurtido") or "").strip()
            if discount_code in _DISCOUNT_CODES_ROYALTY_OR_BONUS:
                return True
    return False


def _parse_main_line_quantity(line: _Element, doc_type: str, line_index: int) -> Decimal:
    text = (_hijos_directos_texto(line).get("Cantidad") or "").strip()
    path = _line_path(doc_type, line_index)
    if not text:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(path)s/«Cantidad» is required to cross-check «MontoTotal» (annex p. 35)."
            )
            % {"path": path}
        )
    try:
        qty = Decimal(text.replace(",", "."))
    except InvalidOperation as exc:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Cantidad» is not a valid decimal (annex p. 35).") % {"path": path}
        ) from exc
    if qty <= 0 or not qty.is_finite():
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Cantidad» must be greater than zero (annex p. 35).") % {"path": path}
        )
    return qty


def _collect_surtido_subtotals(line: _Element) -> tuple[list[Decimal], bool]:
    values: list[Decimal] = []
    for block in _hijos_directos_por_nombre(line, "DetalleSurtido"):
        for surtido_line in _hijos_directos_por_nombre(block, "LineaDetalleSurtido"):
            raw = (_hijos_directos_texto(surtido_line).get("SubTotalSurtido") or "").strip()
            if not raw:
                return [], False
            try:
                values.append(Decimal(raw.replace(",", ".")))
            except InvalidOperation:
                return [], False
    return values, bool(values)


def _expected_line_subtotal_from_surtido(
    surtido_subtotals: list[Decimal],
    main_quantity: Decimal,
) -> Decimal:
    """
    Annex p. 36: with assortment breakdown, «SubTotal» is the sum of «SubTotalSurtido»;
    if there is more than one assortment line, multiply that sum by main line «Cantidad».
    """
    total = sum(surtido_subtotals, start=Decimal("0"))
    if len(surtido_subtotals) > 1:
        return (total * main_quantity).quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP)
    return total.quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP)


def _validate_discount_blocks(
    line: _Element,
    doc_type: str,
    line_index: int,
    monto_total: Decimal,
    *,
    annex_ref: str,
) -> Decimal:
    path = _line_path(doc_type, line_index)
    blocks = _hijos_directos_por_nombre(line, "Descuento")
    if len(blocks) > _MAX_DISCOUNT_BLOCKS:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Descuento» allows at most %(max)s repetitions (%(ref)s).")
            % {"path": path, "max": _MAX_DISCOUNT_BLOCKS, "ref": annex_ref}
        )
    balance = monto_total
    for block_index, block in enumerate(blocks, start=1):
        fields = _hijos_directos_texto(block)
        amount_raw = fields.get("MontoDescuento", "")
        code_raw = (fields.get("CodigoDescuento") or "").strip()
        if not code_raw and not (amount_raw or "").strip():
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/«Descuento[%(bi)s]» must include «MontoDescuento» and «CodigoDescuento» "
                    "when a discount block is present (%(ref)s)."
                )
                % {"path": path, "bi": block_index, "ref": annex_ref}
            )
        amount = _parse_decimal_money(
            amount_raw,
            "MontoDescuento",
            doc_type,
            line_index,
            required=True,
            annex_ref=annex_ref,
        )
        assert amount is not None
        _assert_money_scale(amount, "MontoDescuento", doc_type, line_index)
        if amount < 0:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/«Descuento[%(bi)s]/MontoDescuento» must be non-negative (%(ref)s)."
                )
                % {"path": path, "bi": block_index, "ref": annex_ref}
            )
        if amount > balance:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/«Descuento[%(bi)s]/MontoDescuento» must be less than or equal to the running "
                    "balance after previous discounts (≤ %(bal)s; annex p. 35–36)."
                )
                % {"path": path, "bi": block_index, "bal": balance}
            )
        if not code_raw:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/«Descuento[%(bi)s]/CodigoDescuento» is required when «MontoDescuento» is "
                    "present (Nota 20 / %(ref)s)."
                )
                % {"path": path, "bi": block_index, "ref": annex_ref}
            )
        if len(code_raw) != 2 or code_raw not in CODIGOS_DESCUENTO_NOTA_20_FE_CR:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/«Descuento[%(bi)s]/CodigoDescuento» must be a valid two-digit code "
                    "(Nota 20 / %(ref)s)."
                )
                % {"path": path, "bi": block_index, "ref": annex_ref}
            )
        if code_raw == "99":
            other = (fields.get("CodigoDescuentoOTRO") or "").strip()
            nature = (fields.get("NaturalezaDescuento") or "").strip()
            if not (
                _MIN_LEN_CODIGO_DESCUENTO_OTRO <= len(other) <= _MAX_LEN_CODIGO_DESCUENTO_OTRO
            ):
                raise ErrorValidacionReglasHacienda(
                    _(
                        "%(path)s/«Descuento[%(bi)s]/CodigoDescuentoOTRO» must be between %(omin)s and "
                        "%(omax)s characters when «CodigoDescuento» is 99 (annex p. 36)."
                    )
                    % {
                        "path": path,
                        "bi": block_index,
                        "omin": _MIN_LEN_CODIGO_DESCUENTO_OTRO,
                        "omax": _MAX_LEN_CODIGO_DESCUENTO_OTRO,
                    }
                )
            if not (_MIN_LEN_NATURALEZA_DESCUENTO <= len(nature) <= _MAX_LEN_NATURALEZA_DESCUENTO):
                raise ErrorValidacionReglasHacienda(
                    _(
                        "%(path)s/«Descuento[%(bi)s]/NaturalezaDescuento» must be between %(nmin)s and "
                        "%(nmax)s characters when «CodigoDescuento» is 99 (annex p. 36)."
                    )
                    % {
                        "path": path,
                        "bi": block_index,
                        "nmin": _MIN_LEN_NATURALEZA_DESCUENTO,
                        "nmax": _MAX_LEN_NATURALEZA_DESCUENTO,
                    }
                )
        balance = (balance - amount).quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP)
    return balance


def _validate_rep_line(line: _Element, doc_type: str, line_index: int) -> None:
    path = _line_path(doc_type, line_index)
    fields = _hijos_directos_texto(line)
    if (fields.get("PrecioUnitario") or "").strip():
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«PrecioUnitario» must not be sent for REP (annex p. 35; XSD).") % {"path": path}
        )
    if _hijos_directos_por_nombre(line, "Descuento"):
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«Descuento» must not be used for REP (annex p. 35).") % {"path": path}
        )
    monto_total = _parse_decimal_money(
        fields.get("MontoTotal", ""),
        "MontoTotal",
        doc_type,
        line_index,
        required=True,
        annex_ref="annex p. 35",
    )
    assert monto_total is not None
    _assert_money_scale(monto_total, "MontoTotal", doc_type, line_index)
    if monto_total <= 0:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«MontoTotal» must be greater than zero (annex p. 35).") % {"path": path}
        )
    sub_total = _parse_decimal_money(
        fields.get("SubTotal", ""),
        "SubTotal",
        doc_type,
        line_index,
        required=True,
        annex_ref="annex p. 36",
    )
    assert sub_total is not None
    _assert_money_scale(sub_total, "SubTotal", doc_type, line_index)
    if (fields.get("IVACobradoFabrica") or "").strip():
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«IVACobradoFabrica» does not apply to REP (annex p. 36).") % {"path": path}
        )


def _validate_standard_line(line: _Element, doc_type: str, line_index: int) -> None:
    path = _line_path(doc_type, line_index)
    fields = _hijos_directos_texto(line)
    annex = "annex pp. 35–36"

    unit_price_raw = fields.get("PrecioUnitario", "")
    unit_price = _parse_decimal_money(
        unit_price_raw,
        "PrecioUnitario",
        doc_type,
        line_index,
        required=True,
        annex_ref="annex p. 35",
    )
    assert unit_price is not None
    _assert_money_scale(unit_price, "PrecioUnitario", doc_type, line_index)
    excuse_zero = _line_allows_zero_unit_price_for_surtido(line)
    if unit_price <= 0 and not excuse_zero:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(path)s/«PrecioUnitario» must be greater than zero unless assortment breakdown includes "
                "royalties or bonuses (Nota 20 codes 01 or 03 on «CodigoDescuentoSurtido»; annex p. 35)."
            )
            % {"path": path}
        )

    monto_total = _parse_decimal_money(
        fields.get("MontoTotal", ""),
        "MontoTotal",
        doc_type,
        line_index,
        required=True,
        annex_ref="annex p. 35",
    )
    assert monto_total is not None
    _assert_money_scale(monto_total, "MontoTotal", doc_type, line_index)
    if monto_total <= 0:
        raise ErrorValidacionReglasHacienda(
            _("%(path)s/«MontoTotal» must be greater than zero (%(annex)s).") % {"path": path, "annex": annex}
        )

    quantity = _parse_main_line_quantity(line, doc_type, line_index)
    if not (excuse_zero and unit_price <= 0):
        expected_monto = (quantity * unit_price).quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP)
        if not _money_close(monto_total, expected_monto):
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/«MontoTotal» (%(mt)s) must equal «Cantidad» × «PrecioUnitario» (%(exp)s) "
                    "within tolerance (annex p. 35)."
                )
                % {"path": path, "mt": monto_total, "exp": expected_monto}
            )

    balance_after_discounts = _validate_discount_blocks(
        line, doc_type, line_index, monto_total, annex_ref=annex
    )

    sub_total = _parse_decimal_money(
        fields.get("SubTotal", ""),
        "SubTotal",
        doc_type,
        line_index,
        required=True,
        annex_ref="annex p. 36",
    )
    assert sub_total is not None
    _assert_money_scale(sub_total, "SubTotal", doc_type, line_index)

    surtido_values, all_surtido_subtotals = _collect_surtido_subtotals(line)
    if _linea_declara_surtido(line) and all_surtido_subtotals:
        expected_from_surtido = _expected_line_subtotal_from_surtido(surtido_values, quantity)
        if not (
            _money_close(sub_total, expected_from_surtido)
            or _money_close(sub_total, balance_after_discounts)
        ):
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/«SubTotal» (%(st)s) must match either assortment rule (sum of «SubTotalSurtido» "
                    "with p. 36 quantity rule → %(efs)s) or «MontoTotal» minus line discounts (%(bad)s) "
                    "(%(annex)s)."
                )
                % {
                    "path": path,
                    "st": sub_total,
                    "efs": expected_from_surtido,
                    "bad": balance_after_discounts,
                    "annex": annex,
                }
            )
    else:
        if not _money_close(sub_total, balance_after_discounts):
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/«SubTotal» (%(st)s) must equal «MontoTotal» minus line «Descuento» amounts "
                    "(%(bad)s) (annex p. 36)."
                )
                % {"path": path, "st": sub_total, "bad": balance_after_discounts}
            )

    factory_vat = (fields.get("IVACobradoFabrica") or "").strip()
    if doc_type in {"FEE", "FEC", "REP"}:
        if factory_vat:
            raise ErrorValidacionReglasHacienda(
                _(
                    "%(path)s/«IVACobradoFabrica» does not apply to %(dtype)s (annex p. 36)."
                )
                % {"path": path, "dtype": doc_type}
            )
        return
    if not factory_vat:
        return
    if len(factory_vat) != 2 or factory_vat not in CODIGOS_IVA_COBRADO_FABRICA_NOTA_21_FE_CR:
        raise ErrorValidacionReglasHacienda(
            _(
                "%(path)s/«IVACobradoFabrica» «%(fv)s» is not valid (Nota 21)."
            )
            % {"path": path, "fv": factory_vat}
        )


def aplicar_validacion_linea_detalle_pp35_pp36_hacienda_v44(root: _Element) -> None:
    """Annex pp. 35–36 — line amounts, discount chain, «SubTotal», «IVACobradoFabrica» (Notas 20 and 21)."""
    doc_type, lines = listar_lineas_detalle_servicio_por_raiz(root)
    if not doc_type or not lines:
        return
    for line_index, line in enumerate(lines, start=1):
        if doc_type == "REP":
            _validate_rep_line(line, doc_type, line_index)
        else:
            _validate_standard_line(line, doc_type, line_index)
