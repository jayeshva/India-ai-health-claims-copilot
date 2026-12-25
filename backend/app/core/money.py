"""Money is Decimal, always. Lines reduced by a proportion are paid in whole rupees; the total is rounded once at the end."""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

ZERO = Decimal("0")
PAISE = Decimal("0.01")


def D(value) -> Decimal:
    if value is None or value == "":
        return ZERO
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int,)):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    s = str(value).replace(",", "").replace("₹", "").replace("Rs.", "").replace("Rs", "").replace("INR", "").strip()
    try:
        return Decimal(s)
    except InvalidOperation:
        return ZERO


def rupees(value: Decimal) -> Decimal:
    """Round to whole rupees, half up (83,766.67 -> 83,767)."""
    return D(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def paise(value: Decimal) -> Decimal:
    return D(value).quantize(PAISE, rounding=ROUND_HALF_UP)
