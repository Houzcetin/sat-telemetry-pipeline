import logging
import threading
from collections.abc import Callable

logger = logging.getLogger(__name__)

INITIAL_BACKOFF_S = 1.0
MAX_BACKOFF_S = 30.0


def retry_with_backoff[T](
    fn: Callable[[], T],
    what: str,
    stop_event: threading.Event,
    *,
    initial_delay_s: float = INITIAL_BACKOFF_S,
    max_delay_s: float = MAX_BACKOFF_S,
    retry_on: tuple[type[Exception], ...] = (Exception,),
) -> T | None:
    """Call fn() until it succeeds or stop_event is set, using exponential backoff.

    Doubles the retry delay on each failure (1s, 2s, 4s... capped at 30s) so transient
    broker or database outages are not hammered by tight reconnect loops. Returns None
    if shutdown is requested before fn() succeeds.
    """
    delay_s = initial_delay_s
    attempt = 0

    while not stop_event.is_set():
        attempt += 1
        try:
            return fn()
        except retry_on as exc:
            logger.warning(
                "Connection attempt failed; retrying with exponential backoff",
                extra={
                    "fields": {
                        "target": what,
                        "attempt": attempt,
                        "retry_in_s": delay_s,
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                },
            )
            if stop_event.wait(delay_s):
                return None
            delay_s = min(delay_s * 2.0, max_delay_s)

    return None
