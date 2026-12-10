"""Very small HTML-first server helpers. Every application keeps its own database and routes."""
import html
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from fastapi import Request, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

ROOT=Path(__file__).resolve().parent
DB_PATH=Path(os.environ.get("APP_DB", str(ROOT / "data" / "app.sqlite3")))

def validate_hosted_environment():
    """Never permit a hosted Vercel instance to silently use a local disk."""
    if os.environ.get("VERCEL") == "1" or os.environ.get("VERCEL_ENV"):
        if os.environ.get("VERCEL_ENV") != "preview":
            raise RuntimeError("Only protected preview deployments are supported")
        if os.environ.get("APP_PREVIEW_MODE") != "1":
            raise RuntimeError("Hosted preview must enable synthetic-only access")
        if not os.environ.get("APP_POSTGRES_URL"):
            raise RuntimeError("Hosted preview requires a dedicated PostgreSQL database")
        if len(os.environ.get("APP_RATE_SECRET", "")) < 32:
            raise RuntimeError("Hosted preview requires a persistent rate secret")
        if os.environ.get("APP_ALLOW_INSECURE_LOCAL_COOKIES") == "1":
            raise RuntimeError("Insecure cookies are forbidden on hosted previews")

validate_hosted_environment()

@contextmanager
def db():
    url = os.environ.get("APP_POSTGRES_URL")
    if url:
        from postgres_store import connect
        with connect(url) as con:
            yield con
        return
    DB_PATH.parent.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(DB_PATH,timeout=10)
    try:
        con.row_factory=sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        with con:
            yield con
    finally:
        con.close()

def e(value): return html.escape(str(value or ""),quote=True)

def page(title, body, *, app_title, status_code=200):
    styles = '<link rel="stylesheet" href="/static/ggds.min.css">' if (ROOT/'static'/'ggds.min.css').exists() else ''
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light"><title>{e(title)} · {e(app_title)}</title>{styles}<link rel="stylesheet" href="/static/app.css"></head><body><a class="ggds-skip-link" href="#main">Skip to main content</a><header class="site-header"><strong>{e(app_title)}</strong><nav aria-label="Main navigation"><a href="/#community-board">Community board</a> <a href="/#submit-report">Report an issue</a> <a href="/privacy">Privacy</a></nav></header><main id="main"><p class="hint">Independent open-source service · Not an official Government of Ghana website.</p>{body}</main><footer class="site-footer"><small>Built with GGDS components where available. Unofficial service. Do not submit sensitive data during development.</small></footer></body></html>""",status_code=status_code,headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'strict-origin','X-Frame-Options':'DENY','Content-Security-Policy':"default-src 'self'; style-src 'self'; img-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"})

# First-slice abuse controls. Keep the parsed request body bounded even when
# Content-Length is absent, forged, or the request is transferred in chunks.
FORM_MAX_BYTES = 20_000
RATE_WINDOW_SECONDS = 3600
RATE_LIMIT_PER_HOUR = 10
_RATE_SECRET = os.environ.get("APP_RATE_SECRET", "") or __import__("secrets").token_hex(32)

async def read_small_form(request: Request):
    from urllib.parse import parse_qs
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/x-www-form-urlencoded":
        raise HTTPException(415, "Only URL-encoded forms are accepted")
    length = request.headers.get("content-length")
    if length is not None:
        try:
            declared = int(length)
        except ValueError:
            raise HTTPException(400, "Invalid Content-Length")
        if declared < 0:
            raise HTTPException(400, "Invalid Content-Length")
        if declared > FORM_MAX_BYTES:
            raise HTTPException(413, "Form too large")
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Cross-site form submission blocked")
    body = bytearray()
    async for chunk in request.stream():
        if len(chunk) > FORM_MAX_BYTES - len(body):
            raise HTTPException(413, "Form too large")
        body.extend(chunk)
    try:
        parsed = parse_qs(body.decode("utf-8"), keep_blank_values=True,
                          max_num_fields=8, encoding="utf-8", errors="strict")
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(422, "Invalid form encoding")
    if any(len(values) != 1 for values in parsed.values()):
        raise HTTPException(422, "Duplicate form field")
    return {key: values[0] for key, values in parsed.items()}


def limit_submission(request: Request, endpoint: str):
    """Bound per-client accepted submissions. Defence in depth, not a bot firewall.

    IP identifiers are HMACs rather than stored raw IP addresses. Behind a proxy,
    configure trusted proxy handling at the server, not via client-supplied headers.
    Multi-worker deployments must set the same APP_RATE_SECRET in every worker.
    """
    import hmac
    import hashlib
    import time
    client_ip = request.client.host if request.client else "unknown"
    key = hmac.new(_RATE_SECRET.encode("utf-8"),
                   f"{endpoint}:{client_ip}".encode("utf-8"), hashlib.sha256).hexdigest()
    now = int(time.time())
    with db() as connection:
        connection.execute("""CREATE TABLE IF NOT EXISTS submission_limits (
            client_key TEXT NOT NULL, created_at INTEGER NOT NULL)""")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("DELETE FROM submission_limits WHERE created_at < ?",
                           (now - RATE_WINDOW_SECONDS,))
        seen = connection.execute(
            "SELECT COUNT(*) FROM submission_limits WHERE client_key=? AND created_at > ?",
            (key, now - RATE_WINDOW_SECONDS)).fetchone()[0]
        if seen >= RATE_LIMIT_PER_HOUR:
            raise HTTPException(429, "Too many submissions. Please try again later.",
                                headers={"Retry-After": str(RATE_WINDOW_SECONDS)})
        connection.execute("INSERT INTO submission_limits(client_key, created_at) VALUES(?,?)",
                           (key, now))

def bind_static(app):
    app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')
