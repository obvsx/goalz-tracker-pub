from decimal import Decimal

from app.sparkline import window, resolve, SparkPoint


def test_window_q3_spans_three_calendar_years():
    assert window(2026, 3) == [
        (2024, 4), (2025, 1), (2025, 2), (2025, 3),
        (2025, 4), (2026, 1), (2026, 2), (2026, 3),
    ]


def test_window_q4_spans_two_years():
    assert window(2026, 4)[0] == (2025, 1)
    assert window(2026, 4)[-1] == (2026, 4)


def test_resolve_current_year_hard_link():
    pts = resolve(
        2026, 3,
        own_results={1: Decimal("10"), 2: Decimal("12"), 3: Decimal("15")},
        history_points={},
        prev_year_results={},
    )
    last3 = pts[-3:]
    assert [p.value for p in last3] == [Decimal("10"), Decimal("12"), Decimal("15")]


def test_resolve_prev_year_link():
    pts = resolve(
        2026, 4,
        own_results={1: Decimal("1"), 2: Decimal("2"), 3: Decimal("3"), 4: Decimal("4")},
        history_points={},
        prev_year_results={1: Decimal("9"), 2: Decimal("8"), 3: Decimal("7"), 4: Decimal("6")},
    )
    # window(2026,4) = 2025 Q1..Q4 then 2026 Q1..Q4
    assert [p.value for p in pts[:4]] == [Decimal("9"), Decimal("8"), Decimal("7"), Decimal("6")]


def test_manual_point_overrides_and_fills():
    pts = resolve(
        2026, 3,
        own_results={1: Decimal("10"), 2: Decimal("12"), 3: Decimal("15")},
        history_points={(2024, 4): Decimal("5"), (2025, 1): Decimal("6")},
        prev_year_results={},
    )
    assert pts[0] == SparkPoint(2024, 4, Decimal("5"))
    assert pts[1] == SparkPoint(2025, 1, Decimal("6"))


def test_gaps_when_no_source():
    pts = resolve(2026, 3, own_results={3: Decimal("15")}, history_points={}, prev_year_results={})
    assert pts[0].value is None  # 2024 Q4, no source
    assert pts[-1].value == Decimal("15")
