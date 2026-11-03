"""Download a WhatsApp image or voice note from the Meta Graph API.

Meta's flow is two requests, both with the same bearer token:

1. ``GET https://graph.facebook.com/{version}/{media-id}`` returns JSON with
   a short-lived ``url``.
2. ``GET`` that ``url`` with the same bearer returns the file bytes.

The bytes are stored on ``IksMedia`` in the database. Render's disk is
ephemeral, so the file is not written under ``MEDIA_ROOT``.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

from django.conf import settings

logger = logging.getLogger(__name__)


class WhatsAppMediaError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def max_media_bytes() -> int:
    return int(getattr(settings, "IKS_MEDIA_MAX_BYTES", 10 * 1024 * 1024))


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _read_url(url: str, token: str) -> tuple[bytes, str]:
    request = urllib.request.Request(url, headers=_auth_header(token), method="GET")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            content_type = response.headers.get("Content-Type", "") or ""
            payload = response.read(max_media_bytes() + 1)
    except urllib.error.HTTPError as exc:
        logger.warning("WhatsApp media download failed with HTTP %s.", exc.code)
        raise WhatsAppMediaError("The attachment could not be downloaded.") from None
    except urllib.error.URLError:
        logger.warning("WhatsApp media download could not connect.")
        raise WhatsAppMediaError("The attachment could not be downloaded.") from None
    if len(payload) > max_media_bytes():
        raise WhatsAppMediaError("The attachment is larger than 10 MB and was not stored.")
    mime = content_type.split(";")[0].strip().lower()
    return payload, mime


def download_whatsapp_media(media_id: str) -> tuple[bytes, str]:
    """Return ``(bytes, mime_type)`` for a Graph media id or a direct https URL.

    A direct URL is only used when a test or a sandbox message already has
    the download link. Production webhooks send a media id.
    """

    token = (getattr(settings, "WHATSAPP_ACCESS_TOKEN", "") or "").strip()
    if not token:
        raise WhatsAppMediaError("WhatsApp media download is not configured.")
    reference = (media_id or "").strip()
    if not reference:
        raise WhatsAppMediaError("The attachment id was missing.")
    if reference.startswith("https://") or reference.startswith("http://"):
        return _read_url(reference, token)

    version = (getattr(settings, "WHATSAPP_API_VERSION", "") or "v21.0").strip().strip("/")
    meta_url = f"https://graph.facebook.com/{version}/{reference}"
    body, _mime = _read_url(meta_url, token)
    try:
        info = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WhatsAppMediaError("WhatsApp did not return media details.") from exc
    file_size = int(info.get("file_size") or 0)
    if file_size > max_media_bytes():
        raise WhatsAppMediaError("The attachment is larger than 10 MB and was not stored.")
    download_url = str(info.get("url") or "").strip()
    if not download_url:
        raise WhatsAppMediaError("WhatsApp did not return a download link.")
    data, fetched_mime = _read_url(download_url, token)
    mime = str(info.get("mime_type") or fetched_mime or "").split(";")[0].strip().lower()
    return data, mime
