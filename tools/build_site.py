"""Build the Goalz-tracker landing page: site/index.html, site/examples/ (the static kit pages), site/img/, site/downloads/.

Everything the page shows comes from running the real kit on the fictional demo portfolio:

    backend/.venv/bin/python tools/build_site.py [--out site] [--github URL]

Playwright (installed in backend/.venv) takes the screenshots; without it the page gets placeholders.
"""

from __future__ import annotations

import argparse
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
KIT = REPO / "goalz-workbook"
TEMPLATE = Path(__file__).resolve().parent / "site" / "template.html"
TODAY = "2026-10-20"
WORKBOOK = re.compile(r"^[^_]+_\d{4}\.xlsx$")

# Public zips never carry these: known/ holds masked answers from real files, examples/ the
# Kino/Avto material; neither is needed by the skill (selftest skips the known-answer steps).
SKIP_PARTS = {"known", "examples", "tests", "__pycache__", "work", "sources_real", ".DS_Store"}
APP_SKIP = {"__pycache__", ".venv", "tests", "goalz_backend.egg-info", ".pytest_cache"}
APP_BACKEND = ["pyproject.toml", "seed.py", "serve.py", "migrate.py", ".env.example"]


def _private_exclusions() -> list[str]:
    """The repo paths that are never published (tools/private/publish-exclude.txt); [] in the
    public copy, which has neither the list nor the private files."""
    path = REPO / "tools" / "private" / "publish-exclude.txt"
    if not path.exists():
        return []
    from publish import _lines
    return _lines(path)


# ---------- demo ----------

def run_demo(folder: Path) -> Path:
    if folder.exists():
        shutil.rmtree(folder)
    subprocess.run([sys.executable, str(KIT / "goalz.py"), "demo", str(folder),
                    "--today", TODAY, "--pages"],  # --pages: the separate files the screenshots open
                   check=True, cwd=str(KIT), stdout=subprocess.DEVNULL)
    return folder


def source_file(demo: Path) -> Path | None:
    """The team's goals file shipped with the demo (any .xlsx that is not a <Product>_<Year> workbook)."""
    found = sorted(p for p in demo.rglob("*.xlsx") if not WORKBOOK.match(p.name) and "sources" not in p.parts)
    found = found or sorted(p for p in demo.rglob("*.xlsx") if not WORKBOOK.match(p.name))
    return found[0] if found else None


def source_table(path: Path | None, max_rows: int = 9, max_cols: int = 5) -> str:
    if path is None:
        return '<div class="placeholder">В демо нет исходного файла команды.</div>'
    sys.path.insert(0, str(KIT))
    try:
        from xlsx import read_workbook  # the kit's own stdlib reader
    finally:
        sys.path.remove(str(KIT))
    sheets = read_workbook(str(path))
    rows = [r for r in _rows(sheets[0]) if any(str(c).strip() for c in r)][:max_rows]
    if not rows:
        return '<div class="placeholder">Исходный файл пуст.</div>'
    width = min(max_cols, max(len(r) for r in rows))
    out = ['<table class="src">']
    for i, r in enumerate(rows):
        cells = (list(r) + [""] * width)[:width]
        tag = "th" if i == 0 else "td"
        tds = []
        for c in cells:
            cls = ' class="n"' if tag == "td" and _num(c) else ""
            tds.append(f"<{tag}{cls}>{html.escape(str(c))}</{tag}>")
        out.append("<tr>" + "".join(tds) + "</tr>")
    out.append("</table>")
    return "\n".join(out)


def _rows(sheet) -> list:
    """The kit's Sheet(name, header, rows): header first, then the rows."""
    return [list(sheet.header)] + [list(r) for r in sheet.rows]


def _num(v) -> bool:
    return bool(re.fullmatch(r"-?[\d\s]+([.,]\d+)?\s*%?", str(v).strip()))


# ---------- screenshots ----------

def _png_size(path: Path) -> tuple[int, int]:
    head = Path(path).read_bytes()[16:24]
    return int.from_bytes(head[:4], "big"), int.from_bytes(head[4:], "big")


def take_screenshots(demo: Path, img: Path, product: str, changes_product: str) -> dict:
    keys = ("hero", "portfolio", "results", "changes", "readiness")
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        print(f"warning: no playwright ({type(exc).__name__}); placeholders instead", file=sys.stderr)
        return {k: None for k in keys}
    img.mkdir(parents=True, exist_ok=True)
    page_file = demo / f"{product}_2026.html"
    out: dict = {}
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            print(f"warning: no browser ({str(exc).splitlines()[0][:100]})", file=sys.stderr)
            return {k: None for k in keys}
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=2)
        pg = ctx.new_page()

        def shot(key: str, url: str, tab: str | None = None, period: str | None = None, clip_h: int | None = None,
                 width: int = 1280):
            pg.set_viewport_size({"width": width, "height": 800})
            pg.goto(url)
            pg.evaluate("localStorage.clear()")
            pg.goto(url)
            if period:
                _click(pg, period)
            if tab:
                _click(pg, tab)
            pg.wait_for_timeout(250)
            path = img / f"{key}.png"
            if clip_h:
                h = min(clip_h, pg.evaluate("document.documentElement.scrollHeight"))
                pg.screenshot(path=str(path), clip={"x": 0, "y": 0, "width": width, "height": h})
            else:
                pg.screenshot(path=str(path), full_page=True)
            out[key] = path

        shot("portfolio", (demo / "index.html").as_uri())
        shot("hero", page_file.as_uri(), tab="Results", period="Q3", clip_h=560, width=820)
        shot("results", page_file.as_uri(), tab="Results", period="Q3")
        shot("changes", (demo / f"{changes_product}_2026.html").as_uri(), tab="Goals & changes")
        shot("readiness", page_file.as_uri(), tab="Readiness")
        browser.close()
    return out


def _click(pg, text: str) -> None:
    loc = pg.get_by_role("button", name=re.compile(rf"^\s*{re.escape(text)}\b"))
    if loc.count() == 0:
        loc = pg.get_by_role("tab", name=re.compile(rf"^\s*{re.escape(text)}\b"))
    if loc.count() == 0:
        loc = pg.get_by_text(text, exact=True)
    if loc.count():
        loc.first.click()


def _figure(path: Path | None, alt: str, caption: str) -> str:
    if path is None:
        return f'<div class="placeholder">Снимок «{html.escape(caption)}» не собран: при сборке не было браузера.</div>'
    w, h = _png_size(path)
    return (f'<figure><a href="img/{path.name}"><img src="img/{path.name}" width="{w // 2}" height="{h // 2}" '
            f'loading="lazy" alt="{html.escape(alt, quote=True)}"></a>'
            f'<figcaption>{html.escape(caption)}</figcaption></figure>')


# ---------- downloads ----------

def _kit_files():
    sys.path.insert(0, str(KIT))
    try:
        import make_bundle
    finally:
        sys.path.remove(str(KIT))
    from publish import excluded
    private = _private_exclusions()
    for full, arc in make_bundle._files():
        parts = Path(arc).parts
        if SKIP_PARTS & set(parts) or not os.path.exists(full) or excluded("goalz-workbook/" + arc, private):
            continue
        yield Path(full), arc


def _zip(path: Path, entries) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for full, arc in entries:
            z.write(full, arc)
    return path


def _walk(root: Path, prefix: str, skip: set):
    for full in sorted(root.rglob("*")):
        rel = full.relative_to(root)
        if full.is_file() and not (skip & set(rel.parts)) and full.suffix != ".pyc":
            yield full, f"{prefix}/{rel.as_posix()}"


def build_downloads(out: Path, demo: Path) -> dict:
    if out.exists():
        shutil.rmtree(out)
    skill = _zip(out / "goalz-skill.zip", ((f, f"goalz-workbook/{a}") for f, a in _kit_files()))
    demo_zip = _zip(out / "goalz-demo.zip", _walk(demo, "goalz-demo", {"__pycache__"}))
    app_entries = [(REPO / "backend" / n, f"goalz-app/backend/{n}") for n in APP_BACKEND if (REPO / "backend" / n).exists()]
    app_entries += list(_walk(REPO / "backend" / "app", "goalz-app/backend/app", APP_SKIP))
    app_entries += list(_walk(REPO / "frontend", "goalz-app/frontend", APP_SKIP))
    app_entries += [(f, f"goalz-app/goalz-workbook/{a}") for f, a in _kit_files()]
    app_entries += [(REPO / n, f"goalz-app/{n}") for n in ("goalz", "LICENSE") if (REPO / n).exists()]
    app = _zip(out / "goalz-app.zip", app_entries)
    return {"skill": skill, "demo": demo_zip, "app": app}


def _size(path: Path) -> str:
    n = path.stat().st_size
    return f"{n / 1024:.0f} КБ" if n < 1024 * 1024 else f"{n / 1024 / 1024:.1f} МБ"


# ---------- page ----------

def main_product(demo: Path, src: Path | None) -> str:
    """The product whose team file the hero shows; else the first product."""
    names = sorted(p.stem.rsplit("_", 1)[0] for p in demo.glob("*_2026.html"))
    if not names:
        raise SystemExit("demo produced no product pages")
    if src is not None:
        for n in names:
            if src.name.startswith(n):
                return n
    return names[0]


def changes_product(demo: Path) -> str:
    """The product with the most changes between goals versions (the ↳ marks on its page)."""
    pages = sorted(demo.glob("*_2026.html"))
    best = max(pages, key=lambda p: p.read_text(encoding="utf-8").count("↳"))
    return best.stem.rsplit("_", 1)[0]


def build_site(out: Path, github: str | None = None, work: Path | None = None, product: str | None = None) -> Path:
    out = Path(out)
    tmp = None
    if work is None:
        tmp = tempfile.TemporaryDirectory(prefix="goalz-site-")
        work = Path(tmp.name)
    try:
        work.mkdir(parents=True, exist_ok=True)
        demo = run_demo(work / "goalz-demo")
        src = source_file(demo)
        product = product or main_product(demo, src)
        for sub in ("img", "downloads", "examples", "demo"):
            if (out / sub).exists():
                shutil.rmtree(out / sub)
        (out / "examples").mkdir(parents=True)
        for page in demo.glob("*.html"):
            shutil.copy2(page, out / "examples" / page.name)
        shots = take_screenshots(out / "examples", out / "img", product, changes_product(demo))
        zips = build_downloads(out / "downloads", demo)
        table = source_table(src)
    finally:
        if tmp is not None:
            tmp.cleanup()

    page_shots = "\n".join([
        _figure(shots.get("portfolio"), "Портфель: строка на продукт с отметками целей, результатов и этапа",
                "Портфель: цели, результаты квартала и этап согласования по каждому продукту."),
        _figure(shots.get("results"), "Вкладка Results: оценки квартала и таблица целей",
                "Результаты квартала: взвешенная оценка, semaforo и вклад каждой цели."),
        _figure(shots.get("changes"), "Вкладка Goals & changes: что поменялось между версиями",
                "Цели и изменения: что разделили, перенесли, снизили и почему."),
        _figure(shots.get("readiness"), "Вкладка Readiness: чек-лист по периодам",
                "Готовность: чек-лист по кварталам, каждая отметка ведёт к пробелу."),
    ])
    hero = shots.get("hero")
    if hero is not None:
        w, h = _png_size(hero)
        hero_html = (f'<a href="examples/{html.escape(product)}_2026.html"><img src="img/{hero.name}" width="{w // 2}" '
                     f'height="{h // 2}" alt="Страница продукта {html.escape(product)}: оценки третьего квартала"></a>')
    else:
        hero_html = '<div class="placeholder">Снимок страницы продукта не собран.</div>'
    values = {
        "SOURCE_NAME": html.escape(src.name if src else "goals.xlsx"),
        "PAGE_NAME": html.escape(f"{product}_2026.html"),
        "SOURCE_TABLE": table,
        "HERO_SHOT": hero_html,
        "PAGE_SHOTS": page_shots,
        "DEMO_PRODUCT": html.escape(product),
        "GITHUB": (f'<a class="btn plain" href="{html.escape(github, quote=True)}">GitHub</a>' if github else ""),
    }
    for key, path in zips.items():
        values[f"SIZE_{key}"] = _size(path)
    page = TEMPLATE.read_text(encoding="utf-8")
    page = re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], page)
    index = out / "index.html"
    index.write_text(page, encoding="utf-8")
    if (REPO / "tools" / "private" / "forbidden-words.txt").exists():
        from publish import scan
        hits = scan([out])
        if hits:
            raise SystemExit("private words in the site:\n  " + "\n  ".join(hits))
    return index


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(REPO / "site"))
    ap.add_argument("--github", default=None, help="repo URL; the GitHub button is shown only if given")
    ap.add_argument("--product", default=None, help="demo product shown in the hero and screenshots")
    args = ap.parse_args(argv)
    print(build_site(Path(args.out), github=args.github, work=REPO / "build" / "site-work", product=args.product))
    return 0


if __name__ == "__main__":
    sys.exit(main())
