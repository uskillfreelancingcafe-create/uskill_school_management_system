#!/usr/bin/env bash
set -o errexit

pip install --upgrade pip
pip install -r requirements.txt

python manage.py collectstatic --noinput

if [ -n "${DATABASE_URL:-}" ] || [ "${DB_ENGINE:-}" = "postgresql" ]; then
    python manage.py migrate --noinput
fi
