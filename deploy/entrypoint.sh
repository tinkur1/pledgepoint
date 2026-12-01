#!/bin/sh
# Waits for the database, applies any database changes, then starts the app.
set -e
echo "Waiting for the database..."
until pg_isready -h "${POSTGRES_HOST:-db}" -p "${POSTGRES_PORT:-5432}" -U "${POSTGRES_USER:-pledgepoint}" -q; do sleep 2; done
python manage.py migrate --noinput
python manage.py createcachetable
exec "$@"
