# syntax=docker/dockerfile:1
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive

WORKDIR /app

# Install system dependencies required for GeoDjango (GDAL, GEOS, PROJ) and PostgreSQL
# Note: GeoDjango loads GDAL/GEOS via ctypes; only runtime C shared libraries are needed.
# Avoiding heavy -dev packages (libgdal-dev, libgeos-dev, libproj-dev) saves >1 GB of download/disk space.
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends \
    binutils \
    gdal-bin \
    libgeos-c1v5 \
    proj-bin \
    postgresql-client \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies with pip cache mount
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --upgrade pip && \
    pip install -r requirements.txt

# Copy backend codebase
COPY . .

# Ensure entrypoint is executable
RUN chmod +x /app/entrypoint.sh

# Create static and media directories
RUN mkdir -p /app/staticfiles /app/media

EXPOSE 8000

ENTRYPOINT ["/app/entrypoint.sh"]
# Daphne serves HTTP and WebSocket on one port. The entrypoint binds $PORT.
# A Celery worker overrides this command and does not start Daphne.
CMD ["daphne", "-b", "0.0.0.0", "-p", "8000", "config.asgi:application"]
