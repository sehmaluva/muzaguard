# Muzaguard Backend

Django + Django REST Framework + **GeoDjango (PostGIS)** API for Muzaguard.

> ⚠️ **Scaffold step.** The project/configuration exists, GeoDjango is wired up,
> and the placeholder domain apps are registered- but **no models, APIs,
> business logic, ML, authentication, or flood detection are implemented yet.**

## Stack

- Python **3.12**
- Django (5.1.x)
- Django REST Framework
- `django.contrib.gis` (**GeoDjango**) for spatial queries (proximity, distance
  ranking against flood zones)
- PostgreSQL + **PostGIS** (local or Neon-hosted)

## Placeholder apps

`sensors`, `monitoring`, `forecasting`, `uncertainty`, `alerts`, `rescue`,
`simulation`, `analytics`- registered in `INSTALLED_APPS` but empty for now.

---

## System requirements- GDAL / GEOS (read this first)

GeoDjango is a thin `ctypes` wrapper around the native **GDAL** and **GEOS**
libraries; they must be present on the host (Python packages alone are not
enough). Muzaguard needs `libgdal` and `libgeos_c` available to the loader.

Check whether they're already installed:

```bash
# Any of these printing a path/version means the library is present:
gdalinfo --version            # e.g. "GDAL 3.x.x"
ldconfig -p | grep -E 'libgdal|libgeos_c'
```

Install them if missing:

```bash
# Fedora / RHEL
sudo dnf install gdal gdal-libs geos proj

# Debian / Ubuntu
sudo apt-get install binutils libproj-dev gdal-bin libgdal-dev libgeos-dev

# macOS (Homebrew)
brew install gdal geos proj
```

If the libraries are installed but GeoDjango can't find them, set explicit
paths (the settings module honours these env vars):

```bash
export GDAL_LIBRARY_PATH=/path/to/libgdal.so
export GEOS_LIBRARY_PATH=/path/to/libgeos_c.so
```

---

## Setup

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Choose a database via `.env`

The backend reads a single `DATABASE_URL` (parsed by `dj-database-url`). Switch
targets simply by copying the relevant example to `.env`:

```bash
# Local PostgreSQL/PostGIS
cp .env.local.example .env

# ...or Neon-hosted PostgreSQL/PostGIS
cp .env.neon.example .env
```

Then edit `.env` and fill in real credentials / secret key.

### Run

```bash
python manage.py migrate
python manage.py runserver
```

Admin: <http://localhost:8000/admin/>

---

## Enabling PostGIS

GeoDjango requires the **PostGIS extension** in the target database.

### Local PostgreSQL

```bash
# Start a local PostGIS (via the repo's docker-compose):
docker compose up -d postgis          # from the repo root

# Or, on an existing local Postgres, enable the extension once per database:
psql -d muzaguard -c "CREATE EXTENSION IF NOT EXISTS postgis;"
```

Verify:

```bash
psql -d muzaguard -c "SELECT PostGIS_Version();"
```

### Neon (hosted PostgreSQL)

1. Create a project at <https://neon.tech> and a database.
2. Enable PostGIS by running, in the Neon **SQL Editor** (or via `psql`):

   ```sql
   CREATE EXTENSION IF NOT EXISTS postgis;
   ```

3. Copy the connection string from the Neon dashboard
   (**Connection Details → connection string**). It looks like:

   ```text
   postgresql://<user>:<password>@<endpoint>.neon.tech/<db>?sslmode=require
   ```

4. Put it in `.env` as `DATABASE_URL`, changing the scheme to `postgis://` and
   keeping **`?sslmode=require`** (Neon requires SSL):

   ```text
   DATABASE_URL=postgis://<user>:<password>@<endpoint>.neon.tech/<db>?sslmode=require
   ```

---

## Switching between local and Neon

Because everything is driven by `DATABASE_URL`, switching is just swapping the
active `.env`:

```bash
cp .env.local.example .env    # local PostGIS
# or
cp .env.neon.example  .env    # Neon PostGIS
```

No code changes required.
