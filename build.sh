#!/usr/bin/env bash
# Render/Railway build step. Migrations run before serving (see render.yaml /
# DEPLOY.md), not while building, so a fresh DATABASE_URL is available.
set -o errexit
set -o pipefail
set -o nounset

python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python manage.py collectstatic --noinput
