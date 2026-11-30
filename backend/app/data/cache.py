import functools
import json
from typing import Callable

from .. import store


def cached(namespace: str) -> Callable:
    """Cache a tool's JSON-serializable result in SQLite, keyed by namespace + arguments.

    Exceptions propagate and are not cached, so a source outage is retried next time.
    """

    def decorator(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            key = namespace + ":" + json.dumps([args, kwargs], default=str, sort_keys=True)
            hit = store.cache_get(key)
            if hit is not None:
                return hit
            value = fn(*args, **kwargs)
            store.cache_set(key, value)
            return value

        return wrapper

    return decorator
