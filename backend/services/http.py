import logging
from collections import OrderedDict
from time import monotonic

import httpx

logger = logging.getLogger(__name__)
_cache = OrderedDict()


class ProviderError(Exception):
    pass


async def json_request(client: httpx.AsyncClient, provider: str, method: str, url: str, **kwargs) -> dict:
    try:
        response = await client.request(method, url, **kwargs)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object")
        return data
    except (httpx.HTTPError, ValueError) as exc:
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        # URLs can contain API credentials. Keep request details out of logs.
        logger.warning("%s request failed (%s%s)", provider, type(exc).__name__, f", {status}" if status else "")
        raise ProviderError(provider) from None


def cached(key):
    entry = _cache.get(key)
    if entry is not None and entry[0] > monotonic():
        _cache.move_to_end(key)
        return entry[1]
    _cache.pop(key, None)
    return None


def remember(key, value, seconds):
    _cache[key] = (monotonic() + seconds, value)
    _cache.move_to_end(key)
    if len(_cache) > 256:
        _cache.popitem(last=False)
    return value
