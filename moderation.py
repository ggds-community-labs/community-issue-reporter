"""Staff-only moderation for the Community Issue Reporter. Not production approved."""
import getpass
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import sys
import time
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from core import db, e, page, read_small_form

router = APIRouter(prefix="/staff")
COOKIE = "cir_staff"
LOGIN_NONCE_COOKIE = "cir_staff_login_nonce"
TTL = 8 * 3600
ROLES = ("admin", "reviewer")
STATES = ("pending", "verified", "in_progress", "resolved", "rejected", "withdrawn")
NEXT = {
    "pending": ("verified", "rejected"),
    "verified": ("in_progress", "resolved", "rejected"),
    "in_progress": ("resolved", "rejected"),
    "resolved": (),
    "rejected": (),
    "withdrawn": (),
}
_SECRET = os.environ.get("APP_RATE_SECRET") or secrets.token_hex(32)


def initialize():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS staff_users(
            id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL, role TEXT NOT NULL,
            disabled INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS staff_sessions(
            digest TEXT PRIMARY KEY, user_id INTEGER NOT NULL,
            csrf TEXT NOT NULL, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS staff_login_failures(
            client_key TEXT NOT NULL, at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS moderation_audit(
            id INTEGER PRIMARY KEY, report_id INTEGER NOT NULL,
            actor_id INTEGER NOT NULL, before_status TEXT NOT NULL,
            after_status TEXT NOT NULL, note TEXT NOT NULL, at TEXT NOT NULL);
        """)


def password_hash(password):
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310000)
    return "pbkdf2_sha256$310000$%s$%s" % (salt.hex(), derived.hex())


def verify_password(password, stored):
    try:
        scheme, rounds, salt, expected = stored.split("$")
        if scheme != "pbkdf2_sha256" or int(rounds) != 310000:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(actual, bytes.fromhex(expected))
    except (ValueError, TypeError):
        return False


def create_user(name, password, role):
    name = name.strip().casefold()
    if not re.fullmatch(r"[a-z0-9._-]{3,64}", name):
        raise ValueError("Username must be 3-64 ASCII letters, numbers or ._-")
    if role not in ROLES or not 12 <= len(password) <= 1024:
        raise ValueError("Invalid role or password (12-1024 characters)")
    initialize()
    with db() as con:
        con.execute("INSERT INTO staff_users(username,password_hash,role) VALUES(?,?,?)",
                    (name, password_hash(password), role))


def _staff_user(name):
    name = name.strip().casefold()
    if not re.fullmatch(r"[a-z0-9._-]{3,64}", name):
        raise ValueError("Invalid staff username")
    return name


def list_users():
    """Local operator-only roster; never exposed through the public app."""
    with db() as con:
        return [dict(row) for row in con.execute(
            "SELECT username,role,disabled FROM staff_users ORDER BY role,username")]


def disable_user(name):
    """Offboard a user immediately, revoking all sessions."""
    name = _staff_user(name)
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        user = con.execute("SELECT id,role,disabled FROM staff_users WHERE username=?", (name,)).fetchone()
        if not user:
            raise ValueError("Staff account not found")
        if user["role"] == "admin" and not user["disabled"]:
            active = con.execute(
                "SELECT COUNT(*) FROM staff_users WHERE role='admin' AND disabled=0").fetchone()[0]
            if active <= 1:
                raise ValueError("Cannot disable the last enabled administrator")
        con.execute("UPDATE staff_users SET disabled=1 WHERE id=?", (user["id"],))
        con.execute("DELETE FROM staff_sessions WHERE user_id=?", (user["id"],))


def reset_password(name, password):
    """Rotate credentials and revoke existing sessions in one transaction."""
    name = _staff_user(name)
    if not 12 <= len(password) <= 1024:
        raise ValueError("Password must be 12-1024 characters")
    new_hash = password_hash(password)
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        user = con.execute("SELECT id FROM staff_users WHERE username=?", (name,)).fetchone()
        if not user:
            raise ValueError("Staff account not found")
        con.execute("UPDATE staff_users SET password_hash=? WHERE id=?", (new_hash, user["id"]))
        con.execute("DELETE FROM staff_sessions WHERE user_id=?", (user["id"],))


def _cookie_secure(request):
    local = request.url.hostname in ("localhost", "127.0.0.1", "testserver")
    return not (local and os.environ.get("APP_ALLOW_INSECURE_LOCAL_COOKIES") == "1"
                and request.url.scheme == "http")


def staff(request):
    token = request.cookies.get(COOKIE, "")
    if not 32 <= len(token) <= 128:
        raise HTTPException(401, "Staff sign-in required")
    digest = hashlib.sha256(token.encode()).hexdigest()
    with db() as con:
        user = con.execute("""
            SELECT s.digest,s.csrf,s.expires,u.id,u.username,u.role,u.disabled
            FROM staff_sessions s JOIN staff_users u ON u.id=s.user_id
            WHERE s.digest=?""", (digest,)).fetchone()
    if not user or user["disabled"] or user["expires"] <= int(time.time()):
        raise HTTPException(401, "Staff sign-in required")
    return user


def csrf_check(form, expected):
    token = form.get("csrf", "")
    if not token or len(token) > 128 or not hmac.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(403, "Form verification failed; reload the page")


def _failure_key(request, username):
    ip = request.client.host if request.client else "unknown"
    return hmac.new(_SECRET.encode(), f"login:{ip}:{username}".encode(), hashlib.sha256).hexdigest()


@router.get("/login")
def login_page(request: Request):
    nonce = secrets.token_urlsafe(32)
    html = f"""<h1>Staff sign in</h1><p>For authorised reviewers only.</p>
    <form class="panel stack" method="post" action="/staff/login">
      <input type="hidden" name="csrf" value="{e(nonce)}">
      <label class="ggds-label" for="username">Username</label>
      <input class="ggds-input" name="username" id="username" autocomplete="username" required>
      <label class="ggds-label" for="password">Password</label>
      <input class="ggds-input" name="password" id="password" type="password" autocomplete="current-password" required>
      <button class="ggds-button" type="submit">Sign in</button></form>"""
    response = page("Staff sign in", html, app_title="Community Issue Reporter")
    response.set_cookie(LOGIN_NONCE_COOKIE, nonce, max_age=600, path="/staff",
                        httponly=True, samesite="strict", secure=_cookie_secure(request))
    return response


@router.post("/login")
async def login(request: Request):
    form = await read_small_form(request)
    csrf_check(form, request.cookies.get(LOGIN_NONCE_COOKIE, ""))
    username = form.get("username", "").strip().casefold()
    password = form.get("password", "")
    if len(username) > 64 or len(password) > 1024:
        raise HTTPException(422, "Invalid sign-in fields")
    key = _failure_key(request, username)
    now = int(time.time())
    with db() as con:
        con.execute("DELETE FROM staff_login_failures WHERE at < ?", (now - 900,))
        attempts = con.execute("SELECT COUNT(*) FROM staff_login_failures WHERE client_key=? AND at>=?",
                               (key, now - 900)).fetchone()[0]
    if attempts >= 5:
        raise HTTPException(429, "Too many sign-in attempts", headers={"Retry-After": "900"})
    with db() as con:
        u = con.execute("SELECT * FROM staff_users WHERE username=?", (username,)).fetchone()
    if not u or u["disabled"] or not verify_password(password, u["password_hash"]):
        with db() as con:
            con.execute("INSERT INTO staff_login_failures(client_key,at) VALUES(?,?)", (key, now))
        raise HTTPException(401, "Incorrect username or password")
    secret = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    with db() as con:
        con.execute("DELETE FROM staff_login_failures WHERE client_key=?", (key,))
        con.execute("INSERT INTO staff_sessions(digest,user_id,csrf,expires) VALUES(?,?,?,?)",
                    (hashlib.sha256(secret.encode()).hexdigest(), u["id"], csrf, now + TTL))
    response = RedirectResponse("/staff/reports", status_code=303)
    response.set_cookie(COOKIE, secret, max_age=TTL, path="/staff", httponly=True,
                        samesite="strict", secure=_cookie_secure(request))
    response.delete_cookie(LOGIN_NONCE_COOKIE, path="/staff")
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/reports")
def reports(request: Request, status: str = "pending", category: str = "All",
            q: str = "", page_num: int = 1):
    """Private, bounded triage queue. All filters are parameterised and paginated."""
    actor = staff(request)
    categories = ("All", "Road", "Water", "Streetlight", "Drainage", "Other")
    if (status not in STATES or category not in categories or len(q) > 80
            or page_num < 1 or page_num > 10000):
        raise HTTPException(422, "Invalid queue filters")
    terms = ["status=?"]
    params = [status]
    if category != "All":
        terms.append("category=?")
        params.append(category)
    if q:
        pattern = '%' + q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        terms.append("(title LIKE ? ESCAPE '\\' OR location LIKE ? ESCAPE '\\')")
        params.extend((pattern, pattern))
    predicate = " AND ".join(terms)
    page_size = 20
    with db() as con:
        counts = dict(con.execute("SELECT status,COUNT(*) FROM reports GROUP BY status").fetchall())
        total = con.execute("SELECT COUNT(*) FROM reports WHERE " + predicate, params).fetchone()[0]
        rows = con.execute(
            "SELECT id,title,category,location,status,created_at "
            "FROM reports WHERE " + predicate + " ORDER BY id DESC LIMIT ? OFFSET ?",
            (*params, page_size, (page_num - 1) * page_size)
        ).fetchall()
    tabs = "".join(
        f'<li><a href="/staff/reports?status={s}"{" aria-current=page" if s==status else ""}>'
        f'{e(s.replace("_", " ").capitalize())} <span>{counts.get(s,0)}</span></a></li>'
        for s in STATES)
    category_options = "".join(
        f'<option value="{e(c)}"{" selected" if c==category else ""}>{e(c)}</option>'
        for c in categories)
    items = "".join(
        f'<li class="panel"><span class="cir-kicker">{e(row["category"])} · Report {row["id"]}</span>'
        f'<h3><a href="/staff/reports/{row["id"]}">{e(row["title"])}</a></h3>'
        f'<p class="hint">{e(row["location"])} · {e(row["created_at"][:10])}</p>'
        f'<div class="cir-queue-action"><a href="/staff/reports/{row["id"]}">Review report →</a></div></li>'
        for row in rows)
    results = (f'<ul class="cir-report-grid cir-queue">{items}</ul>' if rows else
               '<div class="panel cir-empty"><h3>No matching reports</h3>'
               '<p>Try another category or search term. The selected queue may be empty.</p></div>')
    pagination = []
    from urllib.parse import urlencode
    for n, label in ((page_num - 1, "Previous"), (page_num + 1, "Next")):
        if n < 1 or (n > page_num and page_num * page_size >= total):
            continue
        query = urlencode({"status": status, "category": category, "q": q, "page_num": n})
        pagination.append(f'<a href="/staff/reports?{e(query)}">{label} page</a>')
    pager = ('<nav class="cir-queue-pager" aria-label="Queue pagination">' +
             " ".join(pagination) + '</nav>') if pagination else ''
    page_count = max(1, (total + page_size - 1) // page_size)
    status_label = status.replace("_", " ").capitalize()
    body = f"""<header class="cir-hero cir-detail cir-staff-hero"><div>
        <p class="cir-kicker">Restricted workspace / Review desk</p><h1>Community review desk</h1>
        <p class="cir-lead">Review submissions, record decisions and follow up with your community.</p>
        <p class="cir-staff-ident">Signed in as <strong>{e(actor['username'])}</strong> · {e(actor['role'])}</p></div>
        <div class="cir-staff-actions"><a href="/staff/account">My account</a>
          {('<a href="/staff/audit">Audit log</a>' if actor['role']=='admin' else '')}
          <form action="/staff/logout" method="post">
            <input type="hidden" name="csrf" value="{e(actor['csrf'])}">
            <button class="ggds-button ggds-button--secondary" type="submit">Sign out</button>
          </form></div></header>
        <section class="cir-triage-stats" aria-label="Review queue summary">
           <div><small>Awaiting review</small><strong>{counts.get('pending',0)}</strong><span>Private submissions</span></div>
           <div><small>Verified</small><strong>{counts.get('verified',0)}</strong><span>On public board</span></div>
           <div><small>In progress</small><strong>{counts.get('in_progress',0)}</strong><span>Tracked updates</span></div>
           <div><small>Resolved</small><strong>{counts.get('resolved',0)}</strong><span>Marked complete</span></div>
        </section>
        <section aria-labelledby="queue-title" class="cir-review-workspace">
        <div class="cir-queue-title"><div><p class="cir-kicker">01 / Triage</p>
          <h2 id="queue-title">Review incoming reports</h2></div>
          <span class="cir-panel-count">{counts.get('pending',0)} awaiting review</span></div>
        <nav aria-label="Report status filters"><ul class="cir-status-nav">{tabs}</ul></nav>
        <form method="get" action="/staff/reports" class="panel cir-queue-filters" aria-label="Filter review queue">
          <input type="hidden" name="status" value="{e(status)}">
          <label for="staff-search">Find a report
             <input id="staff-search" class="ggds-input" name="q" type="search"
                    maxlength="80" value="{e(q)}" placeholder="Title or public landmark"></label>
          <label for="staff-category">Issue type
             <select id="staff-category" class="ggds-select" name="category">{category_options}</select></label>
          <button class="ggds-button" type="submit">Apply filters</button>
          <a href="/staff/reports?status={e(status)}">Clear</a>
        </form>
        <p class="cir-results" role="status">{total} {e(status_label.lower())} report{"s" if total != 1 else ""} matching · Page {page_num} of {page_count}</p>
        {results}{pager}</section>"""
    return page("Review reports", body, app_title="Community Issue Reporter")


@router.get("/reports/{report_id}")
def review(request: Request, report_id: int):
    actor = staff(request)
    with db() as con:
        row = con.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
        history = con.execute("""SELECT a.before_status,a.after_status,a.note,a.at,u.username
          FROM moderation_audit a JOIN staff_users u ON u.id=a.actor_id
          WHERE a.report_id=? ORDER BY a.id DESC LIMIT 30""", (report_id,)).fetchall()
    if not row:
        raise HTTPException(404, "Report not found")
    choices = "".join(f'<option value="{s}">{e(s.replace("_", " "))}</option>' for s in NEXT.get(row["status"], ()))
    controls = ""
    if choices:
        controls = f"""<form method="post" class="panel stack" action="/staff/reports/{report_id}/decision">
          <input type="hidden" name="csrf" value="{e(actor['csrf'])}">
          <label class="ggds-label" for="status">Decision</label><select class="ggds-select" id="status" name="status">{choices}</select>
          <label class="ggds-label" for="note">Review reason (staff only)</label>
          <textarea class="ggds-textarea" name="note" id="note" minlength="10" maxlength="300" required></textarea>
          <button class="ggds-button" type="submit">Record decision</button></form>"""
    audit = "".join(f'<li>{e(x["at"])}: {e(x["username"])} changed {e(x["before_status"])} to {e(x["after_status"])} — {e(x["note"])}</li>' for x in history)
    body = f"""<p><a href="/staff/reports">Back to reports</a></p><h1>Report #{report_id}: {e(row["title"])}</h1>
      <div class="cir-submit"><section class="panel"><h2>Report details</h2><dl><dt>Category</dt><dd>{e(row["category"])}</dd><dt>Location</dt><dd>{e(row["location"])}</dd>
      <dt>Description</dt><dd>{e(row["description"])}</dd><dt>Status</dt><dd>{e(row["status"])}</dd></dl></section>
      <section aria-label="Decision and history">{controls}<h2>Review history</h2>{f"<ul class='cir-timeline'>{audit}</ul>" if audit else "<p>No decisions recorded yet.</p>"}</section></div>"""
    return page("Review report", body, app_title="Community Issue Reporter")


@router.post("/reports/{report_id}/decision")
async def decide(request: Request, report_id: int):
    actor = staff(request)
    if actor["role"] not in ROLES:
        raise HTTPException(403, "Reviewer role required")
    form = await read_small_form(request)
    csrf_check(form, actor["csrf"])
    new = form.get("status", "")
    note = form.get("note", "").strip()
    if new not in STATES or not 10 <= len(note) <= 300:
        raise HTTPException(422, "Choose a valid decision and explain it")
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT status FROM reports WHERE id=?", (report_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Report not found")
        old = row["status"]
        if new not in NEXT.get(old, ()):
            raise HTTPException(409, "Status transition not permitted")
        con.execute("UPDATE reports SET status=? WHERE id=? AND status=?", (new, report_id, old))
        con.execute("""INSERT INTO moderation_audit(report_id,actor_id,before_status,after_status,note,at)
            VALUES(?,?,?,?,?,?)""", (report_id, actor["id"], old, new, note, datetime.now(timezone.utc).isoformat()))
    return RedirectResponse(f"/staff/reports/{report_id}", status_code=303)


@router.get("/account")
def account(request: Request):
    actor = staff(request)
    body = f"""<div class="cir-account"><p class="cir-kicker">Restricted workspace / Settings</p>
    <p><a href="/staff/reports">← Back to review desk</a></p>
    <h1>Protect your account.</h1>
    <p class="cir-lead">You are signed in as <strong>{e(actor['username'])}</strong> ({e(actor['role'])}).
    Change your password here whenever you suspect another person may have access.</p>
    <div class="cir-submit">
      <section class="panel cir-account-note" aria-label="Account security">
        <p class="cir-form-index">SECURITY</p><h2>Your account, your responsibility.</h2>
        <ul><li>Use a unique passphrase that you do not reuse elsewhere.</li>
        <li>Changing it signs you out on every device.</li>
        <li>Do not share your sign-in details or private review links.</li>
        <li>Only the trusted operator can recover a locked account.</li></ul>
      </section>
      <form class="panel cir-form" method="post" action="/staff/account/password" aria-label="Change staff password">
        <input type="hidden" name="csrf" value="{e(actor['csrf'])}">
        <h2>Change password</h2>
        <label class="ggds-label" for="current-password">Current password</label>
        <input class="ggds-input" id="current-password" type="password" name="current"
               autocomplete="current-password" required>
        <label class="ggds-label" for="new-password">New password (at least 12 characters)</label>
        <input class="ggds-input" id="new-password" type="password" name="new"
               autocomplete="new-password" minlength="12" maxlength="1024" required>
        <label class="ggds-label" for="confirm-password">Confirm new password</label>
        <input class="ggds-input" id="confirm-password" type="password" name="confirm"
               autocomplete="new-password" minlength="12" maxlength="1024" required>
        <button type="submit" class="ggds-button">Update password and sign out</button>
      </form>
    </div></div>"""
    return page("Account security", body, app_title="Community Issue Reporter")


@router.post("/account/password")
async def account_password(request: Request):
    actor = staff(request)
    fields = await read_small_form(request)
    csrf_check(fields, actor["csrf"])
    old_password = fields.get("current", "")
    new_password = fields.get("new", "")
    confirmation = fields.get("confirm", "")
    if (len(old_password) > 1024 or not 12 <= len(new_password) <= 1024
            or new_password != confirmation or new_password == old_password):
        raise HTTPException(422, "Enter a new, matching passphrase of at least 12 characters")
    # Verify under the write transaction so an offboard/password reset cannot race
    # a stale authenticated session.
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        user = con.execute(
            "SELECT password_hash,disabled FROM staff_users WHERE id=?", (actor["id"],)
        ).fetchone()
        if not user or user["disabled"] or not verify_password(old_password, user["password_hash"]):
            raise HTTPException(403, "Current password is incorrect")
        con.execute("UPDATE staff_users SET password_hash=? WHERE id=?",
                    (password_hash(new_password), actor["id"]))
        con.execute("DELETE FROM staff_sessions WHERE user_id=?", (actor["id"],))
    response = RedirectResponse("/staff/login?updated=1", status_code=303)
    response.delete_cookie(COOKIE, path="/staff")
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/audit")
def admin_audit(request: Request):
    actor = staff(request)
    if actor["role"] != "admin":
        raise HTTPException(403, "Administrator role required")
    with db() as con:
        rows = con.execute("""SELECT a.report_id,a.before_status,a.after_status,a.note,a.at,u.username
          FROM moderation_audit a JOIN staff_users u ON u.id=a.actor_id
          ORDER BY a.id DESC LIMIT 100""").fetchall()
    items = "".join(f'<li>{e(r["at"])} — {e(r["username"])} changed report #{r["report_id"]} from {e(r["before_status"])} to {e(r["after_status"])}: {e(r["note"])}</li>' for r in rows)
    return page("Moderation audit", f'<h1>Moderation audit</h1><ul>{items}</ul>',
                app_title="Community Issue Reporter")


@router.post("/logout")
async def logout(request: Request):
    actor = staff(request)
    form = await read_small_form(request)
    csrf_check(form, actor["csrf"])
    with db() as con:
        con.execute("DELETE FROM staff_sessions WHERE digest=?", (actor["digest"],))
    response = RedirectResponse("/staff/login", status_code=303)
    response.delete_cookie(COOKIE, path="/staff")
    response.headers["Cache-Control"] = "no-store"
    return response


if __name__ == "__main__":
    # Trusted-operator commands only. No secrets via argv or HTTP.
    args = sys.argv[1:]
    usage = ("Usage:\n"
             "  python moderation.py list-users\n"
             "  python moderation.py add-user USERNAME admin|reviewer\n"
             "  python moderation.py disable-user USERNAME\n"
             "  python moderation.py reset-password USERNAME")
    if not args:
        raise SystemExit(usage)
    try:
        initialize()
        if args == ["list-users"]:
            for user in list_users():
                print(f'{user["username"]}\t{user["role"]}\t{"DISABLED" if user["disabled"] else "enabled"}')
        elif len(args) == 3 and args[0] == "add-user":
            new_password = getpass.getpass("Password (12+ characters): ")
            if new_password != getpass.getpass("Confirm password: "):
                raise ValueError("Passwords differ")
            create_user(args[1], new_password, args[2])
            print("Staff user created.")
        elif len(args) == 2 and args[0] == "disable-user":
            disable_user(args[1])
            print("Staff user disabled; all sessions revoked.")
        elif len(args) == 2 and args[0] == "reset-password":
            new_password = getpass.getpass("New password (12+ characters): ")
            if new_password != getpass.getpass("Confirm password: "):
                raise ValueError("Passwords differ")
            reset_password(args[1], new_password)
            print("Password rotated; all sessions revoked.")
        else:
            raise SystemExit(usage)
    except (ValueError, sqlite3.IntegrityError) as error:
        raise SystemExit(str(error)) from error
