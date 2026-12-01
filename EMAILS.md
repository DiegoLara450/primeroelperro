# Correos de pedidos

El sitio envía dos correos automáticos, ambos en texto plano y HTML:

1. **Al crear el pedido** (`send_order_created`): recibo con artículos, total, enlace a la página del pedido y, si Stripe está configurado y el pedido sigue pendiente, un botón **Pay now** para pagar después.
2. **Al cambiar el estado desde el admin** (`send_order_status`): aviso cuando se marca como *Confirmado*, *Enviado* o *Cancelado*. Solo se envía si el estado cambió realmente.

Los correos usan el idioma y la moneda guardados al hacer el checkout (`Order.language` y `Order.currency`), así que un pedido mexicano se envía en español y MXN aunque el admin esté en inglés.

## Desarrollo

Con `DEBUG=True` no hace falta configurar nada: Django 6.1 usa el backend de consola y los correos aparecen en la terminal del servidor. Ningún correo sale realmente.

## Producción

Configura estas variables de entorno antes de arrancar con `DEBUG=False`:

Con Gmail: activa la verificación en 2 pasos y genera una **contraseña de aplicación** de 16 caracteres en `myaccount.google.com/security`. No uses tu contraseña normal.

```bash
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_HOST_USER=tu-correo@gmail.com
EMAIL_HOST_PASSWORD=contraseña-de-aplicación-de-16-caracteres
EMAIL_USE_TLS=1
DEFAULT_FROM_EMAIL="Primero el Perro <tu-correo@gmail.com>"
SITE_URL="https://www.primeroelperro.com"
```

Si `EMAIL_HOST` está definido, el backend cambia automáticamente a SMTP. También puedes forzarlo con:

```bash
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
```

`SITE_URL` debe ser la URL pública del sitio: se usa para construir «Ver tu pedido» y «Pay now». Si dejas `http://127.0.0.1:8001`, los enlaces solo funcionarán en tu máquina. El botón de pago aparece solo cuando hay `STRIPE_PUBLISHABLE_KEY` y `STRIPE_SECRET_KEY`.

## Comportamiento

- Los errores de envío no rompen el checkout ni la acción del admin: se registran en los logs con `logger.exception`.
- No hay cola de reintento automático; si SMTP falla, el pedido queda creado y se puede reenviar manualmente desde el admin.
- Las plantillas están en `shop/templates/shop/email/` y las traducciones en `locale/es/LC_MESSAGES/django.po`. Tras editarlas, ejecuta `python scripts/compile_translations.py`.
