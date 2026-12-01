"""Choose language and currency from the visitor's region."""

from django.utils import translation

from .region import (
    VALID_CURRENCIES,
    VALID_LANGUAGES,
    detect_country,
    is_latam,
)


class RegionMiddleware:
    """Persist region-based language/currency, with manual overrides.

    Runs after LocaleMiddleware so the region/session preference wins over
    cookie and ``Accept-Language`` detection. Activating here makes every
    view, template and model property use the chosen language.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        code = detect_country(request)
        latam = is_latam(code)

        language = (request.GET.get('language') or request.GET.get('lang') or '').lower()
        if language in VALID_LANGUAGES:
            request.session['django_language'] = language
        else:
            request.session.setdefault(
                'django_language', 'es' if latam else 'en'
            )

        language = request.session['django_language']
        translation.activate(language)
        request.LANGUAGE_CODE = language

        currency = (request.GET.get('currency') or '').upper()
        if currency in VALID_CURRENCIES:
            request.session['currency'] = currency
        else:
            request.session.setdefault(
                'currency', 'MXN' if latam else 'USD'
            )

        return self.get_response(request)
