"""Select evaluated rows without changing the evaluation scope."""
from typing import Literal, TypeVar, Callable, Iterable

ResultFilter = Literal["ALL", "MATCHING", "NON_MATCHING"]
T = TypeVar("T")

def select_results(rows: Iterable[T], selection: ResultFilter, matches: Callable[[T], bool]) -> list[T]:
    if selection == "ALL":
        return list(rows)
    if selection not in ("MATCHING", "NON_MATCHING"):
        raise ValueError("Invalid result selection")
    return [row for row in rows if bool(matches(row)) == (selection == "MATCHING")]
