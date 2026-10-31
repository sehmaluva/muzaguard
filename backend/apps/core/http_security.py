"""Production HTTPS settings that stay off when DEBUG is true."""


def production_https_settings(debug: bool) -> dict:
    """Cookie and redirect flags for TLS terminated by Render.

    Local ``runserver`` keeps ``DEBUG`` true, so this returns nothing and does
    not force ``SECURE_SSL_REDIRECT``. ``SECURE_PROXY_SSL_HEADER`` is set
    separately for every environment: without ``X-Forwarded-Proto: https``
    Django still treats the request as HTTP.
    """
    if debug:
        return {}
    return {
        "SECURE_SSL_REDIRECT": True,
        "SECURE_HSTS_SECONDS": 31536000,
        "SECURE_HSTS_INCLUDE_SUBDOMAINS": True,
        "SECURE_HSTS_PRELOAD": True,
        "SESSION_COOKIE_SECURE": True,
        "CSRF_COOKIE_SECURE": True,
    }
