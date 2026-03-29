from django import template

from stockapp.currency import format_currency

register = template.Library()


@register.filter
def money(value, currency="USD"):
    return format_currency(value, currency)
