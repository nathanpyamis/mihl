from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter
def kina(value, places=2):
    """Format an amount as Papua New Guinea kina: K1,234.00 or -K1,234.00."""
    if value in (None, ""):
        return ""
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return value
    sign = "-" if amount < 0 else ""
    return f"{sign}K{abs(amount):,.{int(places)}f}"


@register.filter
def kina_signed(value, places=0):
    """+K1,200 or -K1,200 (a plus sign for gains), for change figures."""
    text = kina(value, places)
    if text and not text.startswith("-") and Decimal(str(value)) > 0:
        return "+" + text
    return text
