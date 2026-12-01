"""Currency-aware price formatting for templates."""

from decimal import Decimal, ROUND_HALF_UP

from django import template

register = template.Library()

MXN_PER_USD = Decimal('18')
CENT = Decimal('0.01')


def converted_amount(value, currency='USD'):
    """Convert a USD price to the visitor's currency, rounded to cents."""
    amount = Decimal(str(value))
    if currency == 'MXN':
        amount = amount * MXN_PER_USD
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


@register.filter
def money(value, currency='USD'):
    """Format a USD price in the visitor's currency.

    Product prices are stored in USD. For MXN we convert at 18 MXN per USD;
    rounding is to cents, half up.
    """
    if value is None or value == '':
        return ''
    amount = converted_amount(value, currency)
    return f'${amount:,.2f} {currency}'
