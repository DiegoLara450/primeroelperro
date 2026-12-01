#!/usr/bin/env bash
# Seed a fresh production database with the real CJ catalog and demo data.
# Images are NOT downloaded: templates fall back to supplier_image_url, so no
# 76 MB media folder is needed on an ephemeral host.
set -o errexit
set -o pipefail
set -o nounset

# Categories must exist first so the importer reuses /perros/, /gatos/ and
# /destacados/ instead of creating /dogs/, /cats/ and /featured/.
python manage.py seed_demo_data
python manage.py import_products catalogo_completo.csv --no-images
