# Downloads feeds, with an API key if the merchant needs one. A key is only sent over HTTPS and only to the
# merchant's own address: a redirect to another place is refused instead of taking the key along.

import tempfile
import time
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

USER_AGENT = "catalog-ingest/0.1 (https://github.com/Aryan-Pillai7/catalog-ingest)"
LOCAL = {"localhost", "127.0.0.1", "::1"}
RETRIES = 3
PAUSE = 7
MAX_BYTES = 500 * 1024 * 1024


class FeedError(Exception):
    """The feed as a whole cannot be used."""


class SameSite(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, new_url):
        if request.has_header("Authorization") and _site(new_url) != _site(request.full_url):
            raise FeedError("the server redirects to another address, so the API key was not sent there")
        return super().redirect_request(request, fp, code, msg, headers, new_url)


def fetch(url, api_key=None):
    """Returns the response as an open temporary file. Tries again when the server is busy or unreachable."""
    headers = {"User-Agent": USER_AGENT}
    if api_key:
        parts = urlsplit(url)
        if parts.scheme != "https" and parts.hostname not in LOCAL:
            raise FeedError("an API key is only sent over https")
        headers["Authorization"] = f"Bearer {api_key}"
    for attempt in range(1, RETRIES + 1):
        try:
            with build_opener(SameSite).open(Request(url, headers=headers), timeout=30) as response:  # noqa: S310
                return _save(response)
        except (OSError, HTTPException) as error:
            if isinstance(error, HTTPError) and error.code in (401, 403):
                raise FeedError(f"the server refused access (HTTP {error.code}), check the API key") from error
            refused = isinstance(error, HTTPError) and error.code < 500 and error.code != 429
            if refused or attempt == RETRIES:
                raise FeedError(f"download failed: {error}") from error
            time.sleep(PAUSE * attempt)


def _save(response):
    file = tempfile.SpooledTemporaryFile(max_size=10 * 1024 * 1024)
    size = 0
    while chunk := response.read(1024 * 1024):
        size += len(chunk)
        if size > MAX_BYTES:
            file.close()
            raise FeedError("the feed is larger than 500 MB")
        file.write(chunk)
    file.seek(0)
    return file


def _site(url):
    parts = urlsplit(url)
    return parts.scheme, parts.hostname, parts.port
