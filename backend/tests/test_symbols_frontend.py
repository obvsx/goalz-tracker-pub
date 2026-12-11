"""One glyph, one meaning in the app (DESIGN.md "Symbol registry"): band shapes ★ ● ◆ ■,
▲ ▼ reserved for value changes, ▾ ▸ for opening and closing a row."""
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def read(name: str) -> str:
    return (FRONTEND / name).read_text(encoding="utf-8")


def test_sema_mark():
    assert 'const SEMA_MARK = { red: "■", orange: "◆", grey: "●", green: "★", none: "" };' in read("attainment.js")


def test_legend():
    assert "★ ● ◆ ■ semáforo bands (≥115 · 98–115 · 85–98 · ≤85 %)" in read("index.html")


def test_no_triangle_toggle():
    text = read("dashboard.js")
    assert "▼" not in text and "▶" not in text
    assert "▾" in text and "▸" in text


def test_no_old_band_glyphs():
    for name in ("attainment.js", "shell.js", "index.html", "dashboard.js", "evaluate.js", "timeline.js"):
        text = read(name)
        assert "▲" not in text and "▼" not in text, name


def test_flag_means_a_data_problem():
    # ⚑ = a data problem to check (linked-target conflict); off target is the red ■ band alone
    dash, edit = read("dashboard.js"), read("editing.js")
    assert '<span class="flag">⚑</span>' not in dash
    assert 'textContent = "⚑"' not in edit
    assert '<button class="link-badge" data-pop="links:${m.id}" title="linked target conflict">⚑</button>' in dash
