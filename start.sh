#!/bin/sh
set -e

echo "===== STARTUP ====="
echo "DATABASE_URL set: $([ -n "$DATABASE_URL" ] && echo YES || echo NO)"
echo "LLM_PROVIDER: ${LLM_PROVIDER:-mock}"

echo "Collecting static files..."
python manage.py collectstatic --noinput

echo "Running migrations..."
python manage.py migrate --noinput

echo "Ensuring admin user..."
python manage.py create_admin

echo "Seeding component catalog (idempotent)..."
python manage.py seed_workshop

echo "Bootstrapping lifecycle pipeline (idempotent)..."
python manage.py bootstrap_pipeline

echo "Starting gunicorn..."
exec gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 300
