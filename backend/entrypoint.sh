#!/bin/bash
set -e

# Render's Docker Command replaces the image ENTRYPOINT. render.yaml invokes
# this script explicitly so migrate still runs. If a host instead keeps the
# ENTRYPOINT and passes this path as the first argument, drop that repeat.
case "${1:-}" in
  /app/entrypoint.sh|entrypoint.sh) shift ;;
esac

echo "==> Muzaguard Backend Entrypoint starting..."

# Wait for PostGIS database to be ready and auto-enable extension
echo "==> Verifying PostGIS connection and extensions..."
python - <<'EOF'
import sys
import time
import os
import dj_database_url
import psycopg

db_url = os.environ.get("DATABASE_URL", "")
if not db_url:
    print("No DATABASE_URL set, skipping wait.")
    sys.exit(0)

parsed = dj_database_url.parse(db_url)
host = parsed.get("HOST", "localhost")
port = parsed.get("PORT", 5432) or 5432
user = parsed.get("USER", "muzaguard")
password = parsed.get("PASSWORD", "")
dbname = parsed.get("NAME", "muzaguard")

max_retries = 30
for i in range(max_retries):
    try:
        conn = psycopg.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            dbname=dbname,
            connect_timeout=3,
            autocommit=True
        )
        try:
            with conn.cursor() as cur:
                cur.execute("CREATE EXTENSION IF NOT EXISTS postgis;")
                print("==> PostGIS spatial extension verified/activated.")
        except Exception as ext_err:
            print(f"==> Notice: Could not verify PostGIS extension ({ext_err})")
        conn.close()
        print("==> Database is reachable and accepting connections!")
        sys.exit(0)
    except Exception as e:
        print(f"==> Waiting for Database ({host}:{port}/{dbname})... {e}")
        time.sleep(2)

print("==> Could not connect to Database within timeout. Continuing anyway...")
EOF

# Only run migrations and collectstatic on the web backend, not on celery workers.
# Daphne is the web server (HTTP + WebSocket). Gunicorn remains available for
# an HTTP-only override and does not serve WebSockets.
if [ "$1" = "gunicorn" ] || [ "$1" = "daphne" ] || [ "$1" = "python" ]; then
    echo "==> Running Django database migrations..."
    python manage.py migrate --noinput

    echo "==> Collecting Django static files..."
    python manage.py collectstatic --noinput

    echo "==> Ensuring default users (admin, rescue, viewer) exist..."
    python manage.py create_demo_users

    PORT="${PORT:-8000}"
    if [ "$1" = "gunicorn" ]; then
        echo "==> Starting Gunicorn on 0.0.0.0:${PORT}..."
        exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT}" --workers 3 --timeout 120
    fi
    if [ "$1" = "daphne" ]; then
        echo "==> Starting Daphne on 0.0.0.0:${PORT}..."
        exec daphne -b 0.0.0.0 -p "${PORT}" config.asgi:application
    fi
fi

echo "==> Executing application command: $@"
exec "$@"
