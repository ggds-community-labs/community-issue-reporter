"""Issue submission and private tracking; unreviewed reports never appear publicly."""
import secrets
from urllib.parse import urlencode
from datetime import datetime, timezone
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import RedirectResponse
from core import db, e, page, bind_static, read_small_form, limit_submission

TITLE='Community Issue Reporter'
app=FastAPI(title=TITLE,docs_url=None,redoc_url=None,openapi_url=None)
bind_static(app)

def init():
    with db() as conn:
        conn.execute('''CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY, token TEXT UNIQUE NOT NULL, category TEXT NOT NULL,
            title TEXT NOT NULL, description TEXT NOT NULL, location TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL)''')
init()

from moderation import router as staff_router, initialize as initialize_staff
initialize_staff()
app.include_router(staff_router)

STATUSES = {
    'verified': ('Verified', 'info', 'A reviewer confirmed this issue for the public board.'),
    'in_progress': ('In progress', 'warning', 'Work has been recorded as in progress.'),
    'resolved': ('Resolved', 'success', 'A reviewer marked the issue as resolved.'),
}
CATEGORIES = ('Road', 'Water', 'Streetlight', 'Drainage', 'Other')
PAGE_SIZE = 12


def seed_demo():
    """Explicit, idempotent synthetic fixtures. Never called by normal startup."""
    examples = (
        ('Road','Road surface broken near Alder Lane','Alder Ward','in_progress','2026-12-08'),
        ('Water','Low water pressure at the practice market','Lantern Ward','verified','2026-12-07'),
        ('Drainage','Storm channel blocked at the demo footbridge','Mosaic Ward','in_progress','2026-12-06'),
        ('Streetlight','Two lights out along Trial Avenue','Alder Ward','verified','2026-12-05'),
        ('Road','Raised paving at the example bus stop','Kite Ward','resolved','2026-12-04'),
        ('Water','Shared training tap flows again','Mosaic Ward','resolved','2026-12-03'),
        ('Drainage','Standing water beside the rehearsal library','Lantern Ward','verified','2026-12-02'),
        ('Other','Loose handrail beside the training steps','Kite Ward','verified','2026-12-01'),
        ('Streetlight','Broken practice lamp repaired at the mock square','Alder Ward','resolved','2026-11-30'),
        ('Road','Loose gravel on the mock cycle route','Kite Ward','in_progress','2026-11-29'),
        ('Other','Accessibility ramp damaged beside example hall','Mosaic Ward','pending','2026-12-08'),
        ('Water','Leak reported near practice clinic','Lantern Ward','pending','2026-12-07'),
    )
    with db() as conn:
        conn.execute('BEGIN IMMEDIATE')
        conn.execute("""INSERT OR IGNORE INTO staff_users(username,password_hash,role,disabled)
            VALUES ('demo-seed','','reviewer',1)""")
        actor = conn.execute("SELECT id FROM staff_users WHERE username='demo-seed' AND disabled=1").fetchone()
        if actor is None:
            raise RuntimeError('The reserved demo reviewer name is already in use.')
        for category,title,location,status,created in examples:
            if conn.execute("SELECT 1 FROM reports WHERE title=? AND location=?", (title,location)).fetchone():
                continue
            report_id = conn.execute("""INSERT INTO reports(token,category,title,description,location,status,created_at)
                VALUES (?,?,?,?,?,?,?)""", (secrets.token_urlsafe(24),category,title,
                'Fictional test fixture. No actual location, person or incident is represented.',
                location,status,f'{created}T09:00:00+00:00')).lastrowid
            if status == 'pending':
                continue
            transitions = ('verified',) if status == 'verified' else ('verified',status)
            previous = 'pending'
            for index, next_status in enumerate(transitions):
                conn.execute("""INSERT INTO moderation_audit(report_id,actor_id,before_status,after_status,note,at)
                    VALUES (?,?,?,?,?,?)""", (report_id,actor['id'],previous,next_status,
                    'Synthetic review event for the demo fixture.',f'{created}T{10+index}:00:00+00:00'))
                previous = next_status




def badge(status):
    label, tone, _ = STATUSES[status]
    return f'<span class="ggds-tag ggds-tag--{tone}">{label}</span>'


def options(items, selected):
    return ''.join(f'<option{" selected" if item == selected else ""}>{e(item)}</option>' for item in items)


def form(fields=None, errors=None):
    fields, errors = fields or {}, errors or {}
    errors_html = ''
    if errors:
        items = ''.join(f'<li><a href="#{field}">{message}</a></li>' for field, message in errors.items())
        errors_html = f'<section class="ggds-error-summary cir-errors" aria-labelledby="form-errors" tabindex="-1"><h3 id="form-errors">Check your report</h3><ul>{items}</ul></section>'

    def attrs(field):
        return f' aria-invalid="true" aria-describedby="{field}-error"' if field in errors else ''

    def message(field):
        return f'<p class="ggds-error-message" id="{field}-error">{errors[field]}</p>' if field in errors else ''

    return f"""
    <section id="submit-report" class="cir-submit" aria-labelledby="submit-title">
      <div><p class="cir-kicker">Report a problem</p><h2 id="submit-title">Tell us what needs attention</h2>
      <p>Describe a road, water, streetlight or drainage problem. A reviewer checks it before anything appears on the board.</p>
      <ol class="cir-steps"><li><strong>Describe the issue.</strong><br>Use a public landmark to give context.</li>
      <li><strong>Save your receipt.</strong><br>It is your private way to follow the issue.</li>
      <li><strong>Check back.</strong><br>Your receipt shows the latest status.</li></ol>
      </div>
      <form method="post" action="/report" class="panel cir-form" aria-label="Submit a report">
        <div class="cir-form-intro"><span class="cir-form-index">01 / REPORT</span><h3>Start with the essentials.</h3>
          <p>All fields below are required.</p></div>
        {errors_html}
        <label class="ggds-label" for="category">Issue type</label>
        <select class="ggds-select" id="category" name="category" required{attrs('category')}>
          <option value="">Select one</option>{options(CATEGORIES, fields.get('category'))}
        </select>{message('category')}
        <label class="ggds-label" for="title">Short title</label>
        <input class="ggds-input" id="title" name="title" minlength="4" maxlength="100" required value="{e(fields.get('title'))}"{attrs('title')}>{message('title')}
        <label class="ggds-label" for="description">What happened?</label>
        <textarea class="ggds-textarea" id="description" name="description" minlength="10" maxlength="1500" required{attrs('description')}>{e(fields.get('description'))}</textarea>{message('description')}
        <label class="ggds-label" for="location">Location or landmark</label>
        <p class="hint cir-field-hint" id="location-hint">Use a public landmark only. Do not enter a home address or anyone’s personal information.</p>
        <input class="ggds-input" id="location" name="location" minlength="3" maxlength="160" required value="{e(fields.get('location'))}"{' aria-invalid="true" aria-describedby="location-error location-hint"' if 'location' in errors else ' aria-describedby="location-hint"'}>{message('location')}
        <p class="cir-data-note">This is not an emergency service. Share no personal information. Review our <a href="/privacy">privacy information</a> before submitting.</p>
        <button class="ggds-button" type="submit">Send report for review</button>
      </form>
    </section>"""


def date_markup(raw):
    try:
        d = datetime.fromisoformat(raw)
    except (ValueError, TypeError):
        return '<span>Date not recorded</span>'
    return f'<time datetime="{d.date().isoformat()}">{d.strftime("%d %b %Y")}</time>'


@app.get('/')
def home(q: str = '', category: str = 'All', status: str = 'All', order: str = 'latest', page_num: int = 1):
    """Bounded public-only search; never query private fields for this view."""
    categories = ('All', *CATEGORIES)
    if (len(q) > 100 or category not in categories or status not in ('All', *STATUSES)
            or order not in ('latest', 'oldest') or page_num < 1 or page_num > 10000):
        raise HTTPException(422, 'Invalid search or filter. Return to the community board and try again.')
    terms = ["status IN ('verified','in_progress','resolved')"]
    params = []
    if category != 'All':
        terms.append('category = ?')
        params.append(category)
    if status != 'All':
        terms.append('status = ?')
        params.append(status)
    if q:
        pattern = '%' + q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_') + '%'
        terms.append("(title LIKE ? ESCAPE '\\' OR location LIKE ? ESCAPE '\\')")
        params.extend((pattern, pattern))
    predicate = ' AND '.join(terms)
    direction = 'DESC' if order == 'latest' else 'ASC'
    with db() as conn:
        total = conn.execute('SELECT COUNT(*) FROM reports WHERE ' + predicate, params).fetchone()[0]
        tally = conn.execute("SELECT status,COUNT(*) FROM reports WHERE status IN ('verified','in_progress','resolved') GROUP BY status")
        counts = dict(tally.fetchall())
        category_counts = dict(conn.execute("""
            SELECT category, COUNT(*) FROM reports
            WHERE status IN ('verified','in_progress','resolved')
            GROUP BY category""").fetchall())
        recent = conn.execute("""
            SELECT id,title,category,location,status FROM reports
            WHERE status IN ('verified','in_progress','resolved')
            ORDER BY id DESC LIMIT 4""").fetchall()
        published = conn.execute(
            'SELECT id,category,title,location,status,created_at FROM reports WHERE ' + predicate +
            f' ORDER BY id {direction} LIMIT ? OFFSET ?', (*params, PAGE_SIZE, (page_num - 1) * PAGE_SIZE)
        ).fetchall()
    cards = ''.join(
        f'<article class="panel cir-report"><div class="cir-meta"><span>{e(row["category"])}</span>{badge(row["status"])}</div>'
        f'<h3><a href="/issues/{row["id"]}">{e(row["title"])}</a></h3>'
        f'<p class="hint">{e(row["location"])} · {date_markup(row["created_at"])}</p></article>' for row in published)
    stats = ''.join(f'<li><a href="/?status={key}#community-board"><strong>{counts.get(key,0)}</strong><span>{label}</span></a></li>'
                    for key, (label, _, _) in STATUSES.items())
    statuses = '<option value="All">All statuses</option>' + ''.join(
        f'<option value="{key}"{" selected" if key==status else ""}>{label}</option>' for key, (label, _, _) in STATUSES.items())
    links = []
    for n, label in ((page_num-1, 'Previous page'), (page_num+1, 'Next page')):
        if n < 1 or (n > page_num and page_num * PAGE_SIZE >= total):
            continue
        query = urlencode({'q':q,'category':category,'status':status,'order':order,'page_num':n})
        links.append(f'<a href="/?{e(query)}#community-board">{label}</a>')
    pages = f'<nav class="cir-pages" aria-label="Report result pages">{" ".join(links)}</nav>' if links else ''
    max_category = max([1, *category_counts.values()])
    breakdown = ''.join(
        f'<li><span>{e(cat)}</span><progress aria-label="{e(cat)} public reports" max="{max_category}" value="{category_counts.get(cat,0)}">{category_counts.get(cat,0)}</progress><strong>{category_counts.get(cat,0)}</strong></li>'
        for cat in CATEGORIES)
    latest = ''.join(
        f'<li><span class="cir-activity-dot" aria-hidden="true"></span><div><small>{e(item["category"])} · {e(item["location"])}</small>'
        f'<a href="/issues/{item["id"]}">{e(item["title"])}</a></div>{badge(item["status"])}</li>'
        for item in recent)
    snapshot = f"""<section class="cir-dashboard" aria-label="Community snapshot">
        <article class="panel cir-distribution"><div class="cir-panel-heading"><div><p class="cir-kicker">The bigger picture</p>
          <h2>What is being reported</h2></div><span class="cir-panel-count">Public only</span></div>
          <ul>{breakdown}</ul></article>
        <article class="panel cir-activity"><div class="cir-panel-heading"><div><p class="cir-kicker">Latest activity</p>
          <h2>Recently reviewed</h2></div><a href="/#community-board">View board ↗</a></div>
          {f'<ol>{latest}</ol>' if latest else '<p class="hint">Reviewed reports will appear here after staff verification.</p>'}
          </article></section>"""
    # The editorial snapshot belongs to the unfiltered landing experience only.
    # Filtered views must contain only matching results; no off-filter recent items.
    if q or category != 'All' or status != 'All' or order != 'latest' or page_num != 1:
        snapshot = ''
    body = f"""
    <section class="cir-hero"><div>
      <p class="cir-kicker">Local infrastructure · Community board</p>
      <h1>Report a community issue</h1><p class="cir-lead">Show what needs fixing and see what is already being worked on in your community.</p>
      <div class="cir-actions"><a class="ggds-button action" href="#submit-report">Start a report</a>
      <a class="cir-more" href="#community-board">Browse the community board</a></div>
    </div><aside class="cir-overview" aria-labelledby="overview-title"><h2 id="overview-title">Public issue overview</h2>
      <ul class="cir-stats">{stats}</ul><p>Unreviewed reports never appear here.</p>
    </aside></section>
    {snapshot}
    <section class="cir-board" id="community-board" aria-labelledby="board-title">
      <p class="cir-kicker">Track progress</p><h2 id="board-title">Community board</h2>
      <form method="get" action="/#community-board" class="panel cir-filter">
        <label class="ggds-label" for="search">Search reports<input class="ggds-input" id="search" name="q" placeholder="Title or landmark" value="{e(q)}" maxlength="100"></label>
        <label class="ggds-label" for="filter-category">Filter by issue type<select class="ggds-select" id="filter-category" name="category">{options(categories, category)}</select></label>
        <label class="ggds-label" for="filter-status">Status<select class="ggds-select" id="filter-status" name="status">{statuses}</select></label>
        <label class="ggds-label" for="filter-order">Sort by<select class="ggds-select" id="filter-order" name="order"><option value="latest"{" selected" if order=="latest" else ""}>Newest first</option><option value="oldest"{" selected" if order=="oldest" else ""}>Oldest first</option></select></label>
        <button type="submit" class="ggds-button">Filter reports</button><a href="/#community-board">Clear filters</a>
      </form>
      <p class="cir-results">{total} matching public report{"s" if total != 1 else ""} · Page {page_num}</p>
      {f'<div class="cir-report-grid">{cards}</div>' if cards else '<div class="panel cir-empty"><h3>No matching public reports</h3><p>Try fewer filters, or start a report if something needs attention.</p><a href="#submit-report">Start a report</a></div>'}
      {pages}
    </section>
    {form()}"""
    return page('Community board', body, app_title=TITLE)


@app.get('/issues/{report_id}')
def public_detail(report_id: int):
    with db() as conn:
        row = conn.execute("""SELECT id,title,category,location,status,created_at FROM reports
            WHERE id=? AND status IN ('verified','in_progress','resolved')""", (report_id,)).fetchone()
        if row is None:
            return page('Issue not found', '<h1>Issue not found</h1><p>This issue is not listed on the public board.</p><p><a href="/#community-board">Back to the community board</a></p>', app_title=TITLE, status_code=404)
        updates = conn.execute("""SELECT after_status,at FROM moderation_audit
            WHERE report_id=? AND after_status IN ('verified','in_progress','resolved')
            ORDER BY id ASC LIMIT 30""", (report_id,)).fetchall()
    timeline = ''.join(f'<li>{date_markup(u["at"])}<strong>{STATUSES[u["after_status"]][0]}</strong><p>{STATUSES[u["after_status"]][2]}</p></li>' for u in updates)
    if not timeline:
        timeline = '<li><strong>No dated public updates yet</strong><p>Use the current status above to see where this issue stands.</p></li>'
    body = f"""<p><a href="/#community-board">Back to the community board</a></p>
      <header class="cir-hero cir-detail"><div><p class="cir-kicker">{e(row['category'])} · Issue {row['id']}</p>
      <h1>{e(row['title'])}</h1><p class="cir-lead">{e(row['location'])}</p>{badge(row['status'])}</div></header>
      <div class="cir-submit"><section class="panel"><h2>Status timeline</h2><ol class="cir-timeline">{timeline}</ol></section>
      <aside class="panel"><h2>About this issue</h2><dl><dt>Reported</dt><dd>{date_markup(row['created_at'])}</dd><dt>Public landmark</dt><dd>{e(row['location'])}</dd></dl>
      <p class="hint">The public board does not show private descriptions, receipt links or staff notes.</p></aside></div>"""
    return page('Issue details', body, app_title=TITLE)


@app.post('/report')
async def report(request:Request):
    f=await read_small_form(request)
    fields = {key: str(f.get(key, '')).strip() for key in ('category','title','description','location')}
    category, title, desc, location = (fields[k] for k in ('category','title','description','location'))
    errors = {}
    if category not in CATEGORIES: errors['category'] = 'Select an issue type.'
    if not 4<=len(title)<=100: errors['title'] = 'Enter a short title between 4 and 100 characters.'
    if not 10<=len(desc)<=1500: errors['description'] = 'Describe what happened in 10 to 1,500 characters.'
    if not 3<=len(location)<=160: errors['location'] = 'Enter a public landmark between 3 and 160 characters.'
    if errors:
        safe_fields = {key: fields[key][:limit] for key, limit in (('category',30),('title',100),('description',1500),('location',160))}
        return page('Check your report', '<h1>Check your report</h1>' + form(safe_fields, errors), app_title=TITLE, status_code=422)
    limit_submission(request, "report")
    token=secrets.token_urlsafe(24)
    with db() as conn:
        conn.execute('INSERT INTO reports(token,category,title,description,location,status,created_at) VALUES(?,?,?,?,?,?,?)',
            (token,category,title,desc,location,'pending',datetime.now(timezone.utc).isoformat()))
    return RedirectResponse('/track/'+token,status_code=303)

@app.get('/privacy')
def privacy():
    """A transparent preview notice, not a legally approved launch policy."""
    body = """
    <div class="cir-privacy"><p class="cir-kicker">Independent community project</p>
    <h1>Privacy and data information</h1>
    <p class="cir-lead">This project is being prepared for live use. During preview testing, please do not submit real incidents, private addresses, emergency details or personal information.</p>
    <section class="panel"><h2>What a report contains</h2>
    <p>Issue category, short title, description and a public landmark. We do not ask for a name, phone number or email address.</p>
    <p>Reports are stored in the application database. A random receipt link gives access to private status information. Treat it as confidential.</p></section>
    <section class="panel"><h2>Who can see it?</h2>
    <p>Authorised staff can review pending reports. The public board lists a report only after staff verification; it displays the title, category, landmark, date and status, not the full description or staff notes.</p></section>
    <section class="panel"><h2>Withdrawal</h2>
    <p>Use your private receipt to withdraw a report. The report is hidden immediately and its title, location and description are replaced with redacted values. A minimal record and staff audit events remain for integrity and operations.</p></section>
    <section class="panel"><h2>Before real launch</h2>
    <p>The operator must provide a verifiable privacy contact, data controller, lawful basis, retention schedule, deletion process and secure hosting. This preview has not been approved to collect sensitive data.</p></section>
    <p><a href="/">Back to community board</a></p></div>"""
    return page('Privacy information', body, app_title=TITLE)


@app.get('/track/{token}')
def track(token: str):
    if len(token) > 100:
        raise HTTPException(404)
    with db() as conn:
        row = conn.execute('SELECT * FROM reports WHERE token=?', (token,)).fetchone()
    if not row:
        raise HTTPException(404, 'Tracking link not found')
    if row["status"] == "withdrawn":
        body = """<header class="cir-hero cir-detail"><div><p class="cir-kicker">Private receipt</p><h1>Report withdrawn</h1>
        <p class="cir-lead">The report has been withdrawn. Its description and landmark have been redacted, and it is no longer public.</p></div></header>
        <section class="panel cir-receipt"><p><strong>Status:</strong> Withdrawn</p>
        <p>This private receipt remains valid as a record of withdrawal.</p></section>
        <p><a href="/">Return to the community board</a></p>"""
    else:
        body = f"""<header class="cir-hero cir-detail"><div><p class="cir-kicker">Private receipt</p><h1>Report received</h1>
        <p class="cir-lead">Keep this link private. Anyone with the link can read this receipt or withdraw the report.</p></div></header>
        <section class="panel cir-receipt"><span class="cir-form-index">PRIVATE TRACKING</span><h2>{e(row["title"])}</h2>
        <p><strong>Status:</strong> {e(row["status"].replace("_", " ").capitalize())}</p>
        <p><strong>Category:</strong> {e(row["category"])}</p><p><strong>Location:</strong> {e(row["location"])}</p>
        <p>{e(row["description"])}</p></section>
        <div class="panel cir-withdraw"><h2>Need to withdraw this report?</h2>
          <p>This removes it from the public board and permanently redacts the title, description and landmark.</p>
          <form method="post" action="/track/{e(token)}/withdraw">
            <label class="cir-confirm"><input type="checkbox" name="confirm" value="withdraw" required>
            I understand the withdrawal cannot be undone.</label>
            <button type="submit" class="ggds-button ggds-button--secondary">Withdraw and redact report</button>
          </form></div>
        <p><a href="/privacy">Privacy information</a> · <a href="/#submit-report">Submit another report</a></p>"""
    return page('Track report', body, app_title=TITLE)


@app.post('/track/{token}/withdraw')
async def withdraw(request: Request, token: str):
    """The unguessable receipt is the bearer capability. Redact atomically."""
    if not 32 <= len(token) <= 100:
        raise HTTPException(404, "Tracking link not found")
    fields = await read_small_form(request)
    if fields.get("confirm") != "withdraw":
        raise HTTPException(422, "Please confirm withdrawal using the private receipt")
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT id,status FROM reports WHERE token=?", (token,)).fetchone()
        if not row:
            raise HTTPException(404, "Tracking link not found")
        if row["status"] != "withdrawn":
            conn.execute("""
                UPDATE reports SET status='withdrawn', title='Withdrawn by reporter',
                    description='[redacted]', location='[redacted]'
                WHERE token=?""", (token,))
            # Keep the event history (who reviewed, when, and the status change),
            # but do not retain free-form reviewer notes containing personal details.
            conn.execute("""UPDATE moderation_audit SET note='[redacted on withdrawal]'
                WHERE report_id=?""", (row["id"],))
    return RedirectResponse('/track/' + token, status_code=303)


# Preview fixtures and a demo reviewer are installed only in explicit preview mode.
from preview import configure_preview
configure_preview(app, seed_demo)
