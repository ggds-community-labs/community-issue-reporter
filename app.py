"""Issue submission and private tracking; unreviewed reports never appear publicly."""
import secrets
import sys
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

@app.get('/')
def home(q: str = '', category: str = 'All', page_num: int = 1):
    """Public-only search and pagination; no client-side JavaScript."""
    from urllib.parse import urlencode
    categories = ('All', 'Road', 'Water', 'Streetlight', 'Drainage', 'Other')
    if len(q) > 100 or category not in categories or page_num < 1 or page_num > 10000:
        raise HTTPException(422, 'Invalid search, category or page.')
    terms = ["status IN ('verified','in_progress','resolved')"]
    params = []
    if category != 'All':
        terms.append('category = ?')
        params.append(category)
    if q:
        pattern = '%' + q.replace('\\','\\\\').replace('%','\\%').replace('_','\\_') + '%'
        terms.append("(title LIKE ? ESCAPE '\\' OR location LIKE ? ESCAPE '\\')")
        params.extend((pattern, pattern))
    predicate = ' AND '.join(terms)
    with db() as conn:
        total = conn.execute('SELECT COUNT(*) FROM reports WHERE ' + predicate, params).fetchone()[0]
        published = conn.execute(
            'SELECT id,category,title,location,status FROM reports WHERE ' + predicate +
            ' ORDER BY id DESC LIMIT 20 OFFSET ?', (*params, (page_num - 1) * 20)
        ).fetchall()
    cards = ''.join(f'<article class="panel"><h3>{e(r["title"])}</h3><p>{e(r["category"])} · {e(r["location"])}</p><p>Status: {e(r["status"])}</p></article>' for r in published)
    filters = ''.join(f'<option value="{e(item)}"'+ (' selected' if item == category else '') + f'>{e(item)}</option>' for item in categories)
    previous = ('<a href="/?'+e(urlencode({'q':q,'category':category,'page_num':page_num-1}))+'">Previous page</a>') if page_num > 1 else ''
    following = ('<a href="/?'+e(urlencode({'q':q,'category':category,'page_num':page_num+1}))+'">Next page</a>') if page_num * 20 < total else ''
    body="""<h1>Report a community issue</h1><p>Share a local infrastructure problem for review. Public reports are visible only after moderation.</p>
    <form method="post" action="/report" class="panel stack" aria-label="Submit a report">
    <label class="ggds-label" for="category">Issue type</label><select class="ggds-select" id="category" name="category" required><option value="">Select one</option><option>Road</option><option>Water</option><option>Streetlight</option><option>Drainage</option><option>Other</option></select>
    <label class="ggds-label" for="title">Short title</label><input class="ggds-input" id="title" name="title" maxlength="100" required>
    <label class="ggds-label" for="description">What happened?</label><textarea class="ggds-textarea" id="description" name="description" maxlength="1500" required></textarea>
    <label class="ggds-label" for="location">Location or landmark</label><input class="ggds-input" id="location" name="location" maxlength="160" required><p class="hint">Do not include private home addresses or other people's personal information.</p>
    <button class="ggds-button" type="submit">Send report for review</button></form><h2>Verified community reports</h2>"""
    body += f'<form method="get" class="panel"><label class="ggds-label" for="search">Search reports</label><input class="ggds-input" id="search" name="q" value="{e(q)}" maxlength="100"><label class="ggds-label" for="filter-category">Filter by issue type</label><select class="ggds-select" id="filter-category" name="category">{filters}</select><button type="submit" class="ggds-button">Filter reports</button></form>'
    body += f'<p>{total} matching verified reports. Page {page_num}.</p>'
    body += '<div class="grid">'+cards+'</div>' if cards else '<p>No matching verified reports.</p>'
    body += f'<nav aria-label="Report result pages">{previous} &nbsp; {following}</nav>' if previous or following else ''
    return page('Report an issue', body, app_title=TITLE)

@app.post('/report')
async def report(request:Request):
    f=await read_small_form(request)
    category=str(f.get('category','')).strip()
    title=str(f.get('title','')).strip()
    desc=str(f.get('description','')).strip()
    location=str(f.get('location','')).strip()
    if category not in {'Road','Water','Streetlight','Drainage','Other'} or not (4<=len(title)<=100) or not (10<=len(desc)<=1500) or not (3<=len(location)<=160):
        raise HTTPException(422,'Check the issue type, title, description and location, then try again.')
    limit_submission(request, "report")
    token=secrets.token_urlsafe(24)
    with db() as conn:
        conn.execute('INSERT INTO reports(token,category,title,description,location,status,created_at) VALUES(?,?,?,?,?,?,?)',
            (token,category,title,desc,location,'pending',datetime.now(timezone.utc).isoformat()))
    return RedirectResponse('/track/'+token,status_code=303)

@app.get('/track/{token}')
def track(token:str):
    if len(token)>100: raise HTTPException(404)
    with db() as conn: row=conn.execute('SELECT * FROM reports WHERE token=?',(token,)).fetchone()
    if not row: raise HTTPException(404,'Tracking link not found')
    body=f'<h1>Report received</h1><p>Your report is saved. Keep this link private to check its status.</p><div class="panel"><h2>{e(row["title"])}</h2><p><strong>Status:</strong> {e(row["status"])}</p><p><strong>Location:</strong> {e(row["location"])}</p><p>{e(row["description"])}</p></div><p><a href="/">Submit another report</a></p>'
    return page('Track report',body,app_title=TITLE)

if __name__=='__main__' and len(sys.argv)==4 and sys.argv[1]=='moderate':
    report_id=int(sys.argv[2]);status=sys.argv[3]
    if status not in {'pending','verified','in_progress','resolved','rejected'}: raise SystemExit('Invalid status')
    with db() as conn:
        cur=conn.execute('UPDATE reports SET status=? WHERE id=?',(status,report_id))
    print(f'Updated {cur.rowcount} report(s).')
