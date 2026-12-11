from pathlib import Path

from datetime import date

from fastapi import FastAPI, Request
import json
import os
import re

from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.routers import admin as admin_router
from app.routers import dashboard as dashboard_router
from app.routers import evaluate as evaluate_router
from app.routers import import_data as import_router
from app.routers import status as status_router

from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(_app):
    # A fresh database gets its tables on the first start; existing tables are left alone
    # (columns added since are the migrate_*.py scripts' job).
    from app.db import Base, engine
    import app.models  # noqa: F401  (register the tables)
    Base.metadata.create_all(engine)
    yield


# The public demo shows no API docs (GOALZ_SANDBOX=1).
_public = os.environ.get("GOALZ_SANDBOX") == "1"
app = FastAPI(title="Goalz-tracker", lifespan=lifespan,
              **({"docs_url": None, "redoc_url": None, "openapi_url": None} if _public else {}))
from app import limits  # noqa: E402
limits.install(app)

# The app has no login, so it only answers requests addressed to this machine by name:
# a web page elsewhere can't reach it through DNS rebinding. A server behind its own
# domain lists that domain in GOALZ_ALLOWED_HOSTS (comma-separated; "*" turns the check off).
from starlette.middleware.trustedhost import TrustedHostMiddleware  # noqa: E402
ALLOWED_HOSTS = [h.strip() for h in os.environ.get(
    "GOALZ_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]").split(",") if h.strip()]
if "*" not in ALLOWED_HOSTS:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)
app.include_router(dashboard_router.router)
app.include_router(admin_router.router)
app.include_router(evaluate_router.router)
app.include_router(import_router.router)
app.include_router(status_router.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


_FRONTEND = Path(__file__).resolve().parent.parent.parent / "frontend"
app.mount("/static", StaticFiles(directory=_FRONTEND), name="static")

# The path the app is served under behind a proxy ("/demo" on the public site; "" locally).
# The proxy strips it before the request reaches the app; pages and redirects put it back.
BASE = os.environ.get("GOALZ_BASE_PATH", "").rstrip("/")
if BASE and not re.fullmatch(r"(/[A-Za-z0-9_-]+)+", BASE):
    raise RuntimeError("GOALZ_BASE_PATH must look like /demo")
_pages: dict[str, str] = {}


def _page(name: str) -> HTMLResponse:
    """A frontend page with the base path in its links and in window.GOALZ_BASE (api.js and
    shell.js build every URL from it)."""
    text = _pages.get(name)
    if text is None:
        text = (_FRONTEND / name).read_text(encoding="utf-8")
        text = re.sub(r'\b(href|src|action)="/', lambda m: f'{m.group(1)}="{BASE}/', text)
        text = text.replace("<head>", "<head>\n  <script>window.GOALZ_BASE = %s;</script>" % json.dumps(BASE), 1)
        _pages[name] = text
    return HTMLResponse(text)


def _redirect(path: str) -> RedirectResponse:
    return RedirectResponse(BASE + path, status_code=307)


# The live demo: a private copy of the demo database per visitor (app/sandbox.py).
from app import sandbox  # noqa: E402
if sandbox.ENABLED:
    sandbox.install(app, BASE)


# Structure: Portfolio (/) → product · year (/product/{id}/{year}, tabs Results
# and Goals) → Data (/import, /edit, /admin, /evaluate). Old URLs redirect.

def _period_param(request: Request) -> str:
    p = request.query_params.get("period") or request.query_params.get("quarter")
    if p is None:
        return ""
    p = p.upper().lstrip("Q")
    if p in ("0", "FY"):
        return "?period=FY"
    return f"?period=Q{p}" if p in ("1", "2", "3", "4") else ""


@app.get("/")
def index(request: Request):
    # An old dashboard bookmark (/?product=7&year=2026&quarter=3) lands on its product page.
    product = request.query_params.get("product")
    if product and product.isdigit():
        year = request.query_params.get("year") or str(date.today().year)
        if not year.isdigit():
            year = str(date.today().year)
        return _redirect(f"/product/{product}/{year}{_period_param(request)}")
    return _page("status.html")


@app.get("/product")
def product_page_saved():
    # No id in the URL: the page opens the remembered product and rewrites the URL.
    return _page("index.html")


@app.get("/product/{product_id}/{year}")
def product_page(product_id: int, year: int):
    return _page("index.html")


@app.get("/edit")
def edit_page():
    return _page("editing.html")


@app.get("/timeline")
def timeline_page(request: Request):
    # The timeline is now the Results tab's FY view.
    product = request.query_params.get("product")
    year = request.query_params.get("year")
    if product and product.isdigit() and year and year.isdigit():
        return _redirect(f"/product/{product}/{year}?period=FY")
    return _redirect("/product?period=FY")


@app.get("/evaluate")
def evaluate_page():
    return _page("evaluate.html")


@app.get("/import")
def import_page():
    return _page("import.html")


@app.get("/admin")
def admin_page():
    return _page("admin.html")


@app.get("/status")
def status_page(request: Request):
    qs = request.url.query
    return _redirect("/" + (f"?{qs}" if qs else ""))
