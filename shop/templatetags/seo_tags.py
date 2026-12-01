"""Template helpers for structured data."""

import json

from django import template
from django.utils.safestring import mark_safe

register = template.Library()


@register.filter
def json_ld(data):
    """Render a JSON-LD script tag, escaping characters that could close it."""
    if not data:
        return ''
    payload = (
        json.dumps(data, ensure_ascii=False)
        .replace('<', '\\u003c')
        .replace('>', '\\u003e')
        .replace('&', '\\u0026')
    )
    return mark_safe(
        f'<script type="application/ld+json">{payload}</script>'
    )
