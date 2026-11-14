"""Keep /api/ failures in JSON.

Django's default 404 and 500 pages are HTML. The dashboard treats any HTML
body as a routing failure ("returned HTML instead of JSON"), including a
real server error from ``/api/monitoring/nodes/``.
"""

import logging

from django.http import JsonResponse

logger = logging.getLogger(__name__)


class ApiJsonErrorMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not request.path.startswith("/api/"):
            return response
        content_type = response.get("Content-Type", "")
        if response.status_code >= 400 and "text/html" in content_type:
            logger.warning(
                "Replaced HTML API error %s for %s",
                response.status_code,
                request.path,
            )
            return JsonResponse(
                {"detail": f"Request failed ({response.status_code})."},
                status=response.status_code,
            )
        return response
