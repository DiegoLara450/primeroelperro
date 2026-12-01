"""Send a test email through the configured Django mail backend."""

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Send a test receipt-style email to verify mail delivery.'

    def add_arguments(self, parser):
        parser.add_argument(
            'email',
            nargs='?',
            default='diegolara450@gmail.com',
            help='Destination address (defaults to the store owner).',
        )

    def handle(self, *args, **options):
        to = options['email']
        backend = settings.MAILERS['default']['BACKEND']

        text = (
            'Hola,\n\n'
            'Este es un correo de prueba de Primero el Perro.\n'
            'Si lo recibes, el envío por SMTP está funcionando.\n\n'
            f'Sitio: {settings.SITE_URL}\n'
            f'Backend: {backend}\n\n'
            '— Primero el Perro'
        )
        html = (
            '<div style="font-family:Arial,Helvetica,sans-serif;color:#14252d;">'
            '<p>Hola,</p>'
            '<p>Este es un <strong>correo de prueba</strong> de Primero el Perro. '
            'Si lo recibes, el envío por SMTP está funcionando.</p>'
            f'<p>Sitio: {settings.SITE_URL}<br>Backend: {backend}</p>'
            '<p>— Primero el Perro</p>'
            '</div>'
        )

        message = EmailMultiAlternatives(
            'Prueba de correo — Primero el Perro',
            text,
            settings.DEFAULT_FROM_EMAIL,
            [to],
        )
        message.attach_alternative(html, 'text/html')

        try:
            message.send(using='default')
        except Exception as exc:
            raise CommandError(f'No se pudo enviar el correo: {exc}') from exc

        if 'console' in backend:
            self.stdout.write(self.style.WARNING(
                f'Backend de consola: el correo se imprimió arriba, '
                f'no llegó a la bandeja de {to}.'
            ))
        else:
            self.stdout.write(self.style.SUCCESS(
                f'Correo de prueba enviado a {to} usando {backend}'
            ))
