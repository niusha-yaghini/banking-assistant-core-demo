from collections.abc import Iterator
from contextlib import contextmanager
from time import perf_counter


def elapsed_ms(start: float) -> float:
    return round((perf_counter() - start) * 1000, 2)


@contextmanager
def measure(timings: dict[str, float], stage: str) -> Iterator[None]:
    started = perf_counter()
    try:
        yield
    finally:
        timings[stage] = elapsed_ms(started)
