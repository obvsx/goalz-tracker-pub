from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass
class SparkPoint:
    year: int
    quarter: int
    value: Decimal | None


def window(year: int, quarter: int, count: int = 8) -> list[tuple[int, int]]:
    slots: list[tuple[int, int]] = []
    y, q = year, quarter
    for _ in range(count):
        slots.append((y, q))
        q -= 1
        if q == 0:
            q = 4
            y -= 1
    return list(reversed(slots))


def resolve(
    year: int,
    quarter: int,
    own_results: dict[int, Decimal | None],
    history_points: dict[tuple[int, int], Decimal | None],
    prev_year_results: dict[int, Decimal | None],
) -> list[SparkPoint]:
    points: list[SparkPoint] = []
    for (y, q) in window(year, quarter):
        value: Decimal | None
        if (y, q) in history_points:            # manual override wins first, any slot
            value = history_points[(y, q)]
        elif y == year and q <= quarter:         # current-year hard link
            value = own_results.get(q)
        elif y == year - 1:                      # prev-year linked metric
            value = prev_year_results.get(q)
        else:
            value = None                         # gap (older than Y-1, no manual point)
        points.append(SparkPoint(y, q, value))
    return points
