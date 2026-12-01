# Primero el Perro

Tienda dropshipping de accesorios y juguetes para perros y gatos, con catálogo real de CJ, precios en USD/MXN, interfaz en español e inglés, carrito, checkout manual o pago con Stripe embebido y correos bilingües.

## Arranque local

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver 127.0.0.1:8001
```

El sitio queda en `http://127.0.0.1:8001/`. En desarrollo los correos se imprimen en la consola. Para configurar keys u otros secretos, copia `.env.example` a `.env` y llena los valores; el proyecto lo lee automáticamente.

## Región, idioma y moneda

- `?country=MX` (o cabeceras `CF-IPCountry`, `X-Country-Code`, `X-Geo-Country`) elige región.
- Latinoamérica → español y MXN; resto del mundo → inglés y USD.
- `?language=es|en`, `?lang=es|en` y `?currency=MXN|USD` son override manual.
- Preferencias guardadas en sesión; los selectors conservan `q` y `country`.

Los precios se guardan en USD. La conversión a MXN es **18 MXN = 1 USD** con redondeo `ROUND_HALF_UP`.

## Pagos

Sin keys, el checkout crea el pedido y el pago se confirma desde el admin. Con `STRIPE_PUBLISHABLE_KEY` y `STRIPE_SECRET_KEY`, el Payment Element se monta en la misma página: los datos de tarjeta van del navegador directamente a Stripe. El webhook es la confirmación definitiva.

Con keys configuradas, el recibo incluye un enlace **Pay now** a `/pagar/<token>/` para completar el pago después. Esa página reutiliza el mismo PaymentIntent si ya existe, así que no se generan cobros duplicados. Sin keys, el checkout sigue siendo manual y el correo solo muestra el pedido.

Ver **[STRIPE.md](STRIPE.md)** para variables, webhook local y tarjetas de prueba.

## Operaciones con CJ

La integración es opcional: sin `CJ_API_KEY` o `CJ_ACCESS_TOKEN` no se hace ninguna llamada de red. Con credenciales, el flujo es:

1. Al confirmar un pedido (pago Stripe verificado o acción de admin **Mark as confirmed**), se crea el pedido en CJ con `payType=3` por defecto: se reserva pero **no se cobra** el saldo de CJ. Para pagar automáticamente usa `CJ_PAY_TYPE=2` o paga el pedido desde My CJ.
2. Las variantes reales (`vid` + `variantSku`) se resuelven desde el SKU del catálogo y se guardan en el producto.
3. `cj_sync` consulta `getOrderDetail` y `trackInfo`, guarda número de rastreo, transportista, estado y URL, marca el pedido como enviado y envía un correo de aviso **una sola vez**.
4. `cj_sync` también refresca inventario por SKU y desactiva temporalmente los productos sin stock; los reactiva cuando vuelve a haber existencia.

Acciones de admin: **Send to CJ**, **Sync stock from CJ** y **Sync tracking from CJ**.

```bash
python manage.py cj_send_order 8 --sandbox
python manage.py cj_sync --products --product-id 26
python manage.py cj_sync --orders --limit 50
python manage.py cj_sync
```

Ver **[CJ.md](CJ.md)** para variables, endpoints, idempotencia y cómo validar con credenciales reales.

## Correos

Recibo al crear el pedido y aviso cuando el admin cambia el estado, en el idioma y moneda guardados en la orden. Sin SMTP, los correos se imprimen en la consola del servidor. Para envío real con Gmail, activa la verificación en 2 pasos, genera una contraseña de aplicación y completa `EMAIL_HOST`, `EMAIL_HOST_USER` y `EMAIL_HOST_PASSWORD` en `.env`. Recuerda poner un `SITE_URL` real: los enlaces del correo usan ese valor. Ver **[EMAILS.md](EMAILS.md)**.

## Cupones y puntos

En el carrito hay un bloque «Descuentos y puntos»:

- **Cupones**: porcentaje o monto fijo en USD, con mínimo, límite de usos y fecha de caducidad. Se aplican desde `/admin/shop/coupon/`.
- **Puntos**: 1 punto por cada USD pagado. Se acumulan cuando el pedido se confirma o se paga, y se pueden canjear en el siguiente pedido (20 puntos = $1 USD, máximo 20% del carrito).
- **Niveles**: Bronce (1×), Plata desde 100 puntos acumulados (1,25×) y Oro desde 500 (1,5×). El nivel aumenta los puntos ganados en compras futuras.
- Los puntos se identifican por el correo de checkout, sin crear cuentas de usuario.

En local dejé cupones de prueba (`BIENVENIDO`, `MASCOTA20`, `REGALO5`) y la cuenta `demo@primeroelperro.test` con 200 puntos. En producción créalos desde el admin. Si un pago con Stripe falla antes de crear el cargo, los puntos y el uso del cupón se devuelven automáticamente.

## Catálogo

Las filas del CSV incluyen SKU, costos, fotos y nombres/descripciones en ambos idiomas. Ver **[IMPORTAR_PRODUCTOS.md](IMPORTAR_PRODUCTOS.md)**:

```bash
python manage.py import_products catalogo_completo.csv --dry-run
python manage.py import_products catalogo_completo.csv
```

Los 30 productos en rebaja muestran un **-15%** sobre el precio de lista. El precio final (`sale_price`) no cambió: se ajustó `price` a `sale_price / 0.85` redondeado hacia arriba. Los 5 productos sin `sale_price` siguen a precio normal. Si actualizas un `sale_price`, recalcula `price` con la misma fórmula para conservar el descuento.

## Producción

Variables mínimas:

```bash
DJANGO_DEBUG=0
DJANGO_SECRET_KEY=<clave larga y aleatoria>
ALLOWED_HOSTS=primeroelperro.com,www.primeroelperro.com
SITE_URL=https://primeroelperro.com
SECURE_PROXY_SSL_HEADER=1
SECURE_SSL_REDIRECT=1
SECURE_HSTS_SECONDS=31536000
EMAIL_HOST=smtp.example.com
EMAIL_PORT=587
EMAIL_HOST_USER=hola@primeroelperro.com
EMAIL_HOST_PASSWORD=<password>
DEFAULT_FROM_EMAIL='Primero el Perro <hola@primeroelperro.com>'
```

Con esas variables, `python manage.py check --deploy` pasa sin avisos. Si no usas proxy, omite `SECURE_PROXY_SSL_HEADER` y `SECURE_SSL_REDIRECT`.

Recolectar estáticos:

```bash
python manage.py collectstatic --noinput
```

## Deploy

El proyecto está listo para Render/Railway con Gunicorn, WhiteNoise y Postgres. Render puede crear todo desde `render.yaml`; Railway usa `railway.json`. Ver **[DEPLOY.md](DEPLOY.md)** para variables, sembrado del catálogo y creación del usuario admin.

## Calidad y mantenimiento

```bash
python manage.py test shop          # 52 pruebas
python manage.py check
python manage.py makemigrations --check --dry-run
python scripts/compile_translations.py   # tras editar locale/es/LC_MESSAGES/django.po
```

`robots.txt` y `sitemap.xml` se generan automáticamente. Cada ficha de producto incluye JSON-LD `Product` con la moneda del visitante.
