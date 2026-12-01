# Importing dropshipping products (CSV)

The project already includes an importer. It reads a CSV, creates or updates products and downloads their images. All money values are stored in **USD**. The storefront converts them for display: **MXN** for Mexico and Latin America, **USD** everywhere else. It also shows the site in **Spanish** for Mexico/Latin America and **English** everywhere else. Both choices can be changed with `?currency=` and `?language=` and are remembered in the session.

## 1. Test without saving anything

```bash
cd ~/Desktop/primeroelperro
source .venv/bin/activate
python manage.py import_products ejemplo_productos.csv --dry-run
```

## 2. Import for real

```bash
python manage.py import_products ejemplo_productos.csv
```

Products show up at http://127.0.0.1:8001/ with their “Add to cart” button.

## CSV columns

| Column | Required | Description |
| --- | --- | --- |
| `name` | yes | Product name |
| `price` | yes | Selling price in USD. Accepts `349`, `349.00`, `$1,234.50`, `1.234,50` |
| `slug` | no | URL slug. Generated from the name when missing |
| `category` | no | Created if missing. Default: `Dropshipping` |
| `description` | no | Product text in English |
| `name_es` | no | Product name in Spanish (shown to Latin American visitors) |
| `description_es` | no | Product text in Spanish |
| `sale_price` | no | Holiday price; when lower than `price`, the product appears in **Holiday sale** |
| `image_url` | no | http/https image URL; downloaded to `media/products/` |
| `sku` | no | Supplier identifier; prevents duplicates on re-import |
| `supplier` | no | Supplier name (CJ, Zendrop, etc.) |
| `cost` | no | Supplier cost in USD (not shown in the store) |
| `shipping_estimate` | no | Estimated shipping in USD, included in the final price |
| `available` | no | `yes` / `no`, `true` / `false`, `1` / `0` |

Spanish column names are still accepted: `name`/`nombre`, `price`/`precio`, `image_url`/`imagen_url`, `sku`/`sku_proveedor`, etc. The Spanish text columns also accept `nombre_es`/`spanish_name` and `descripcion_es`/`spanish_description`. The CSV must be UTF-8.

## Options

```bash
# Assign every row to one supplier and one category
python manage.py import_products products.csv --supplier "Zendrop" --category "Dogs"

# Skip image downloads (useful when the supplier has no public URLs)
python manage.py import_products products.csv --no-images

# Download images again even if the URL is unchanged
python manage.py import_products products.csv --force-images
```

## How products are matched

1. If there is a `sku` (and `supplier`), a product with that pair is **updated**.
2. Otherwise it looks for the `slug` and **updates** it.
3. If nothing matches, a new product is **created**.

That's why you can re-run the CSV as often as you want without duplicating products. Prices are read from the CSV every time.

## Images

- Only `http`/`https` URLs, up to 10 MB.
- Allowed formats: JPG, PNG, WebP and GIF.
- If an image fails, the product is still saved and a warning is printed.
- Images are stored in `media/products/YYYY/MM/DD/`. The original URL is kept in `supplier_image_url` to avoid unnecessary re-downloads.

## In the admin

http://127.0.0.1:8001/admin/ → **Shop → Products**. The main section has both the English and Spanish name/description fields. The collapsed **Supplier (dropshipping)** section holds supplier, SKU, image URL, cost and estimated shipping. Cost and SKU are not shown in the store.

## Orders

Checkout works: the customer fills in their details at `/checkout/`, an order is created and a copy of every product (name, price, quantity, supplier SKU) is saved under **Shop → Orders**. Statuses are Awaiting payment → Confirmed → Shipped → Cancelled.

There is no online payment or automatic order sending to the supplier yet: payment is confirmed manually from the admin.

## Translations

Interface strings live in `locale/es/LC_MESSAGES/django.po`. After editing it, rebuild the binary catalog (gettext CLI tools are not required):

```bash
python scripts/compile_translations.py
```

Product and category translations are database fields (`name_es`, `description_es`) editable from the admin or CSV. Search matches both languages.
