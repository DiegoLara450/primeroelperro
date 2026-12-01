# Deploy de Primero el Perro (Render / Railway)

Django **no corre en Netlify**: necesita un proceso Python persistente y base de datos. Esta guía deja el proyecto listo para **Render** (recomendado) o **Railway**.

## Qué se preparó

- `requirements.txt`: Gunicorn, WhiteNoise, `dj-database-url`, psycopg 3 y Pillow.
- `primeroelperro/settings.py`: lee `DATABASE_URL`, `CSRF_TRUSTED_ORIGINS` y sirve estáticos con WhiteNoise en producción.
- `build.sh`: instala dependencias y corre `collectstatic`.
- `Procfile`: arranca Gunicorn en `$PORT`.
- `render.yaml`: Blueprint con Postgres, migraciones antes de servir y sembrado inicial del catálogo.
- `railway.json`: mismo arranque para Railway.
- `seed_catalog.sh` + `seed_demo_data`: crean las categorías públicas (`/perros/`, `/gatos/`, `/destacados/`), importan los 30 productos rebajados y los cupones demo sin descargar imágenes.

Las fotos vienen de `supplier_image_url` (URL real de CJ) cuando no hay imagen local. Así el deploy no necesita la carpeta `media/` de 76 MB. Las imágenes que subas desde el admin en producción **no persistirán** hasta que se use almacenamiento de objetos (S3/Cloudinary).

## Render (más fácil)

1. Sube el proyecto a GitHub. Hoy la carpeta **no es un repo**; si aún no lo es:

   ```bash
   cd /Users/diegolara/Desktop/primeroelperro
   git init
   git add .
   git commit -m "Prepare Django deploy"
   git remote add origin https://github.com/TU_USUARIO/primeroelperro.git
   git push -u origin main
   ```

   `.env`, `db.sqlite3` y `media/` quedan fuera por `.gitignore`. Nunca subas secretos.

2. En Render: **New → Blueprint** y selecciona el repo. Render leerá `render.yaml`.
3. Cuando te pida variables, completa:

   | Variable | Valor |
   | --- | --- |
   | `EMAIL_HOST` | `smtp.gmail.com` |
   | `EMAIL_HOST_USER` | tu Gmail |
   | `EMAIL_HOST_PASSWORD` | contraseña de aplicación de 16 caracteres |
   | `DEFAULT_FROM_EMAIL` | `Primero el Perro <tu-correo@gmail.com>` |
   | `STRIPE_PUBLISHABLE_KEY`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | tus keys de Stripe (o déjalas vacías para checkout manual) |
   | `CJ_API_KEY`, `CJ_ACCESS_TOKEN` | opcionales; déjalas vacías para no llamar a CJ |

4. Espera a que el deploy termine. `initialDeployHook` importa el catálogo y crea los cupones la primera vez.
5. Crea tu usuario de administrador desde **Shell**:

   ```bash
   python manage.py createsuperuser
   ```

6. Abre `https://primeroelperro.onrender.com/`.

## Railway

1. Crea el proyecto desde el repo y agrega un servicio **PostgreSQL**. Railway inyecta `DATABASE_URL`.
2. En **Variables** agrega las mismas variables de la tabla anterior, más:

   ```env
   DJANGO_DEBUG=0
   DJANGO_SECRET_KEY=clave-larga-y-aleatoria
   ALLOWED_HOSTS=.railway.app
   CSRF_TRUSTED_ORIGINS=https://TU-SERVICIO.up.railway.app
   SITE_URL=https://TU-SERVICIO.up.railway.app
   SECURE_PROXY_SSL_HEADER=1
   SECURE_SSL_REDIRECT=1
   SECURE_HSTS_SECONDS=31536000
   DB_SSL_REQUIRE=1
   ```

3. `railway.json` ya corre migraciones y arranca Gunicorn. Siembra el catálogo una sola vez:

   ```bash
   railway run ./seed_catalog.sh
   railway run python manage.py createsuperuser
   ```

## Después del primer deploy

- **Dominio propio**: cambia `SITE_URL`, `ALLOWED_HOSTS` y `CSRF_TRUSTED_ORIGINS` con tu dominio real. Los enlaces de los correos usan `SITE_URL`; si dejas `127.0.0.1`, nadie podrá abrirlos.
- **Stripe**: en el dashboard agrega el webhook `https://TU_DOMINIO/stripe/webhook/` y copia el `whsec_...` a `STRIPE_WEBHOOK_SECRET`. Sin keys, el botón “Pagar ahora” no aparece.
- **Correo**: genera la contraseña de aplicación en `myaccount.google.com/security`. Si no hay `EMAIL_HOST`, los correos se imprimen en los logs y no llegan a ninguna bandeja.
- **Rebajas**: los precios ya vienen con `-15%` en `catalogo_completo.csv`. Si cambias `sale_price`, recalcula `price` como se explica en `README.md`.
- **Plan gratis**: Render/Railway duermen el servicio cuando no hay tráfico; el primer request puede tardar unos segundos.

## Verificación local antes de subir

```bash
source .venv/bin/activate
python manage.py test shop -v 1
python manage.py check
python manage.py check --deploy   # con DEBUG=0 y variables de producción
python manage.py makemigrations --check --dry-run
```
