"""Configure Gmail SMTP in .env interactively, without editing files by hand."""

import getpass
import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

EMAIL_KEYS = (
    'EMAIL_HOST',
    'EMAIL_PORT',
    'EMAIL_HOST_USER',
    'EMAIL_HOST_PASSWORD',
    'EMAIL_USE_TLS',
    'DEFAULT_FROM_EMAIL',
)


class Command(BaseCommand):
    help = 'Ask for a Gmail app password and write the SMTP settings to .env.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--email',
            default='diegolara450@gmail.com',
            help='Gmail address used to send and receive.',
        )
        parser.add_argument(
            '--password',
            default='',
            help='App password. If omitted it is asked interactively.',
        )

    def handle(self, *args, **options):
        email = (options['email'] or '').strip() or 'diegolara450@gmail.com'
        password = options['password'] or os.environ.get(
            'GMAIL_APP_PASSWORD', ''
        ) or getpass.getpass('Contraseña de aplicación de Gmail (16 caracteres): ')
        password = password.strip().replace(' ', '')

        if len(password) != 16:
            raise CommandError(
                'La contraseña de aplicación debe tener 16 caracteres. '
                'La generas en Google Account > Seguridad > Verificación en 2 pasos.'
            )

        env_path = Path(settings.BASE_DIR) / '.env'
        existing = env_path.read_text(encoding='utf-8').splitlines() if env_path.exists() else []

        # Replace both active and commented-out versions of these settings.
        kept = []
        for line in existing:
            normalized = line.strip().lstrip('#').strip()
            if any(normalized.startswith(f'{key}=') for key in EMAIL_KEYS):
                continue
            kept.append(line)

        block = [
            '# --- Correo real con Gmail (generado por setup_gmail) ---',
            'EMAIL_HOST=smtp.gmail.com',
            'EMAIL_PORT=587',
            f'EMAIL_HOST_USER={email}',
            f'EMAIL_HOST_PASSWORD={password}',
            'EMAIL_USE_TLS=1',
            f'DEFAULT_FROM_EMAIL=Primero el Perro <{email}>',
        ]

        content = '\n'.join([*kept, '', *block]).strip() + '\n'
        env_path.write_text(content, encoding='utf-8')
        os.chmod(env_path, 0o600)

        self.stdout.write(self.style.SUCCESS(
            f'.env actualizado para enviar correos desde {email}.'
        ))
        self.stdout.write(self.style.WARNING(
            'Ahora ejecuta: python manage.py send_test_email '
            f'{email}  (en un proceso nuevo, para que cargue el SMTP).'
        ))
