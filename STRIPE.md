# Stripe embebido (sin salir del sitio)

El checkout acepta pagos con tarjeta mediante **Stripe Payment Element** dentro de `/checkout/`.

**Los datos de la tarjeta nunca pasan por Django.** Stripe.js los envía directamente a Stripe. En el servidor solo se crea el `PaymentIntent` con el monto y se verifica el resultado.

## Estado actual

Stripe está **desactivado** hasta que configures las keys. Mientras tanto el checkout sigue funcionando exactamente como antes: crea el pedido y el pago se confirma desde el admin.

En cuanto defines `STRIPE_PUBLISHABLE_KEY` y `STRIPE_SECRET_KEY`, el checkout muestra:

- **Continuar al pago**: abre el formulario de tarjeta embebido en la misma página.
- **Confirmar manualmente en su lugar**: mantiene el flujo anterior.

## Variables de entorno

La forma más cómoda en local es copiar `.env.example` a `.env` y llenar los valores. El proyecto lee ese archivo automáticamente (las variables reales del sistema tienen prioridad). Nunca subas `.env` a un repositorio.

```bash
STRIPE_PUBLISHABLE_KEY=pk_test_...
STRIPE_SECRET_KEY=sk_test_...
STRIPE_WEBHOOK_SECRET=whsec_...
SITE_URL="http://127.0.0.1:8001"
```

En producción usa las keys `pk_live_...` / `sk_live_...` y la URL pública HTTPS. Nunca pongas la secret key en el código ni en el repositorio.

## Cómo funciona

1. El cliente llena los datos de envío.
2. Django crea el pedido en estado **Esperando pago** y un `PaymentIntent` de Stripe.
3. Stripe.js monta el Payment Element en la misma página.
4. `stripe.confirmPayment()` confirma la tarjeta. No hay redirección para tarjetas normales; 3DS puede mostrar su propio diálogo.
5. Django vuelve a consultar Stripe y marca el pedido como **Confirmado**.
6. El webhook de Stripe confirma lo mismo de forma independiente: es la fuente definitiva.

Solo se aceptan métodos que no redirigen (`automatic_payment_methods.allow_redirects = never`). La moneda es `USD` o `MXN`; para MXN se usa la misma conversión de 18 MXN por USD que el resto del sitio.

## Webhook

El endpoint es:

```
POST /stripe/webhook/
```

Con Stripe CLI para probar en local:

```bash
stripe listen --forward-to 127.0.0.1:8001/stripe/webhook/
```

Copia el `whsec_...` que imprime en `STRIPE_WEBHOOK_SECRET`.

Si no tienes Stripe CLI instalado, puedes verificar la firma real con un evento generado localmente:

```bash
python scripts/test_stripe_webhook.py pi_XXXX
```

El script usa el `whsec_...` de `.env`, busca el pedido por su `PaymentIntent` y envía el evento firmado al endpoint local.

Se manejan `payment_intent.succeeded` y `payment_intent.payment_failed`. Las firmas se verifican con `stripe.Webhook.construct_event`; una firma inválida devuelve 400.

## Tarjetas de prueba

- Éxito: `4242 4242 4242 4242`
- Requiere autenticación 3DS: `4000 0025 0000 3155`
- Rechazada: `4000 0000 0000 0002`

Cualquier fecha futura y CVC sirven.

## Instalación

El SDK ya está en el entorno y en `requirements.txt`:

```bash
pip install -r requirements.txt
```

Tras cambiar las variables de entorno, reinicia el servidor. El admin muestra el ID del `PaymentIntent`, la fecha de pago y permite reenviar el recibo.
