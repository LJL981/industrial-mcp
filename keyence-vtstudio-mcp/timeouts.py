"""Bounded worker and review waits without subtracting absolute process deadlines."""

import threading
from contextlib import contextmanager


@contextmanager
def time_limit(seconds, on_timeout=None):
    """Use a relative wait. Cancel and join before returning the process to its caller."""
    expired = threading.Event()

    def fire():
        expired.set()
        if on_timeout:
            on_timeout()

    timer = threading.Timer(seconds, fire)
    timer.daemon = True
    timer.start()
    try:
        yield expired
    finally:
        timer.cancel()
        timer.join()
