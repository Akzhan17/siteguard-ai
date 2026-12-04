"""Server-side connection to the optional processing service."""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class ServiceError(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, target):
        return None


def service_call(path, *, query=None, data=None, media=None, binary=False):
    origin = os.getenv("QORGAN_AI_URL", "").rstrip("/")
    token = os.getenv("QORGAN_API_KEY")
    bits = urlsplit(origin)
    local = bits.hostname in ("127.0.0.1", "localhost", "::1")
    if not token or not bits.hostname or bits.username or bits.password or bits.path or bits.query or bits.fragment or (
        bits.scheme != "https" and not (bits.scheme == "http" and local)
    ):
        raise ServiceError("Configure the private inference service.")
    url = origin + path + (f"?{urlencode(query)}" if query else "")
    headers = {"Authorization": f"Bearer {token}"}
    if media:
        headers["Content-Type"] = media
    request = Request(url, data=data, headers=headers)
    try:
        with build_opener(NoRedirect()).open(request, timeout=120) as response:
            raw = response.read(100 * 1024 * 1024 + 1)
        if len(raw) > 100 * 1024 * 1024:
            raise ServiceError("The service response exceeds the download limit.")
        return raw if binary else json.loads(raw)
    except HTTPError as error:
        try:
            message = json.loads(error.read(8192)).get("detail")
        except (ValueError, OSError):
            message = None
        raise ServiceError(message if isinstance(message, str) and len(message) <= 250
                           else f"Inference service returned HTTP {error.code}.") from None
    except (URLError, OSError, ValueError):
        raise ServiceError("The inference service is unavailable.") from None
