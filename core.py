"""Very small HTML-first server helpers. Every application keeps its own database and routes."""
import html
import os
import sqlite3
from pathlib import Path
from fastapi import Request, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

ROOT=Path(__file__).resolve().parent
DB_PATH=Path(os.environ.get("APP_DB", str(ROOT / "data" / "app.sqlite3")))

def db():
    DB_PATH.parent.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(DB_PATH,timeout=10)
    con.row_factory=sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    return con

def e(value): return html.escape(str(value or ""),quote=True)

def page(title, body, *, app_title):
    styles = '<link rel="stylesheet" href="/static/ggds.min.css">' if (ROOT/'static'/'ggds.min.css').exists() else ''
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light"><title>{e(title)} · {e(app_title)}</title>{styles}<link rel="stylesheet" href="/static/app.css"></head><body><a class="ggds-skip-link" href="#main">Skip to main content</a><header class="site-header"><strong>{e(app_title)}</strong><nav aria-label="Main navigation"><a href="/">Home</a></nav></header><main id="main"><p class="hint">Independent open-source service · Not an official Government of Ghana website.</p>{body}</main><footer class="site-footer"><small>Built with GGDS components where available. Unofficial service. Do not submit sensitive data during development.</small></footer></body></html>""",headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Frame-Options':'DENY','Content-Security-Policy':"default-src 'self'; style-src 'self'; img-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"})

def form_guard(request: Request):
    if request.headers.get('content-length') and int(request.headers['content-length'])>20_000: raise HTTPException(413, 'Form too large')
    origin=request.headers.get('origin')
    if origin and origin.rstrip('/') != str(request.base_url).rstrip('/'):
        raise HTTPException(403,'Cross-site form submission blocked')

def bind_static(app):
    app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')
