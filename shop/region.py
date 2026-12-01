"""Region detection shared by middleware, templates and messages."""

# Mexico and Latin America: Spanish and MXN. Everywhere else: English and USD.
LATAM_CODES = {
    'AR', 'BO', 'BR', 'CL', 'CO', 'CR', 'CU', 'DO', 'EC', 'GT', 'HN',
    'HT', 'MX', 'NI', 'PA', 'PE', 'PR', 'PY', 'SV', 'UY', 'VE',
}
VALID_CURRENCIES = {'USD', 'MXN'}
VALID_LANGUAGES = {'en', 'es'}

COUNTRY_NAMES = {
    'AR': 'Argentina',
    'AU': 'Australia',
    'BE': 'Belgium',
    'BO': 'Bolivia',
    'BR': 'Brazil',
    'CA': 'Canada',
    'CH': 'Switzerland',
    'CL': 'Chile',
    'CN': 'China',
    'CO': 'Colombia',
    'CR': 'Costa Rica',
    'CU': 'Cuba',
    'DE': 'Germany',
    'DO': 'the Dominican Republic',
    'EC': 'Ecuador',
    'ES': 'Spain',
    'FR': 'France',
    'GB': 'the United Kingdom',
    'GT': 'Guatemala',
    'HN': 'Honduras',
    'IE': 'Ireland',
    'IN': 'India',
    'IT': 'Italy',
    'JP': 'Japan',
    'KR': 'South Korea',
    'MX': 'Mexico',
    'NI': 'Nicaragua',
    'NL': 'the Netherlands',
    'NZ': 'New Zealand',
    'PA': 'Panama',
    'PE': 'Peru',
    'PL': 'Poland',
    'PT': 'Portugal',
    'PY': 'Paraguay',
    'SE': 'Sweden',
    'SV': 'El Salvador',
    'US': 'the United States',
    'UY': 'Uruguay',
    'VE': 'Venezuela',
}

COUNTRY_NAMES_ES = {
    'AR': 'Argentina',
    'AU': 'Australia',
    'BE': 'Bélgica',
    'BO': 'Bolivia',
    'BR': 'Brasil',
    'CA': 'Canadá',
    'CH': 'Suiza',
    'CL': 'Chile',
    'CN': 'China',
    'CO': 'Colombia',
    'CR': 'Costa Rica',
    'CU': 'Cuba',
    'DE': 'Alemania',
    'DO': 'la República Dominicana',
    'EC': 'Ecuador',
    'ES': 'España',
    'FR': 'Francia',
    'GB': 'el Reino Unido',
    'GT': 'Guatemala',
    'HN': 'Honduras',
    'IE': 'Irlanda',
    'IN': 'India',
    'IT': 'Italia',
    'JP': 'Japón',
    'KR': 'Corea del Sur',
    'MX': 'México',
    'NI': 'Nicaragua',
    'NL': 'los Países Bajos',
    'NZ': 'Nueva Zelanda',
    'PA': 'Panamá',
    'PE': 'Perú',
    'PL': 'Polonia',
    'PT': 'Portugal',
    'PY': 'Paraguay',
    'SE': 'Suecia',
    'SV': 'El Salvador',
    'US': 'Estados Unidos',
    'UY': 'Uruguay',
    'VE': 'Venezuela',
}


def valid_code(value):
    value = (value or '').strip().upper()
    return value if len(value) == 2 and value.isalpha() else None


def is_latam(code):
    return code in LATAM_CODES


def detect_country(request):
    """Guess the visitor country from query, proxy headers or language.

    The result is stored in the session so it survives links without
    ``?country=``. Production gets the code from Cloudflare/proxy headers.
    """
    code = valid_code(request.GET.get('country'))

    for header in (
        'HTTP_CF_IPCOUNTRY',
        'HTTP_X_COUNTRY_CODE',
        'HTTP_X_GEO_COUNTRY',
    ):
        if code:
            break
        code = valid_code(request.META.get(header))

    accept_language = request.META.get('HTTP_ACCEPT_LANGUAGE') or ''

    if not code:
        for part in accept_language.split(','):
            tag = part.split(';')[0].strip().replace('-', '_')
            pieces = tag.split('_')
            if len(pieces) > 1 and valid_code(pieces[-1]):
                code = valid_code(pieces[-1])
                break

    # Spanish without a region, or es-419, points to Latin America.
    if not code:
        languages = accept_language.lower()
        if 'es-419' in languages or languages.strip().startswith('es'):
            code = 'MX'

    if code:
        request.session['visitor_country_code'] = code
    else:
        code = request.session.get('visitor_country_code')

    return code


def country_display(code, language='en'):
    if not code:
        return None
    if language == 'es':
        return COUNTRY_NAMES_ES.get(code, code)
    return COUNTRY_NAMES.get(code, code)
