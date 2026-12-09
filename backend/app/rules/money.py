"""Decimal money arithmetic, half-up rounding, and INR/currency display formatting.

This module centralizes all monetary calculations in `Decimal` (avoiding binary
floating-point drift), provides Indian digit-grouping formatting (`format_inr`),
and defines the Pydantic `Money` type that serializes to two-decimal strings.
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Annotated, Any

from pydantic import AfterValidator, PlainSerializer

TWO_PLACES = Decimal("0.01")


def to_decimal(value: Decimal | int | float | str) -> Decimal:
    """Convert a numeric or string input into a finite Decimal."""
    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, bool):
        raise ValueError("Boolean is not a valid monetary amount.")
    else:
        try:
            dec = Decimal(str(value).strip())
        except InvalidOperation as exc:
            raise ValueError(f"Invalid monetary value: {value!r}") from exc
    if not dec.is_finite():
        raise ValueError(f"Monetary value must be finite: {value!r}")
    return dec


def round_money(value: Decimal | int | float | str) -> Decimal:
    """Round a monetary value half-up to exactly two decimal places."""
    return to_decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def serialize_money_str(value: Decimal) -> str:
    """Serialize a Decimal monetary value as a fixed two-decimal string."""
    return f"{round_money(value):.2f}"


Money = Annotated[
    Decimal,
    AfterValidator(to_decimal),
    PlainSerializer(serialize_money_str, return_type=str, when_used="json"),
]


def _group_indian_digits(int_digits: str) -> str:
    """Format an unsigned integer digit string with Indian 3,2,2 grouping."""
    if len(int_digits) <= 3:
        return int_digits
    last_three = int_digits[-3:]
    leading = int_digits[:-3]
    groups: list[str] = []
    while len(leading) > 2:
        groups.append(leading[-2:])
        leading = leading[:-2]
    if leading:
        groups.append(leading)
    groups.reverse()
    return f"{','.join(groups)},{last_three}"


def format_inr(amount: Decimal | int | float | str) -> str:
    """Format an amount in INR with ₹ symbol and Indian digit grouping."""
    rounded = round_money(amount)
    sign = "-" if rounded < 0 else ""
    abs_str = f"{abs(rounded):.2f}"
    int_part, frac_part = abs_str.split(".")
    grouped = _group_indian_digits(int_part)
    return f"{sign}₹{grouped}.{frac_part}"


def format_money(amount: Decimal | int | float | str, currency: str) -> str:
    """Format an amount using INR grouping for INR or international grouping otherwise."""
    code = currency.strip().upper()
    if code == "INR":
        return format_inr(amount)
    rounded = round_money(amount)
    return f"{code} {rounded:,.2f}"


def format_inr_with_usd(amount_inr: Decimal, amount_usd: Decimal) -> str:
    """Format an INR amount paired with its dated USD equivalent."""
    return f"{format_inr(amount_inr)} (about {format_money(amount_usd, 'USD')} at the dated rate)"


def serialize_details_for_json(value: Any) -> Any:
    """Recursively convert Decimal instances in details dicts into strings for JSON output."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: serialize_details_for_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [serialize_details_for_json(item) for item in value]
    return value
