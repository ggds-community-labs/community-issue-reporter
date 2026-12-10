
from fastapi.testclient import TestClient
from app import app
from core import db


def test_public_timeline_does_not_publish_private_fields():
    c = TestClient(app)
    with db() as con:
        issue = con.execute("""INSERT INTO reports(token,category,title,description,location,status,created_at)
            VALUES(?,?,?,?,?,?,?)""", ('never-share-receipt','Water','Synthetic outage','Private report description',
            'Fictional civic square','in_progress','2026-12-09')).lastrowid
        unpublished = con.execute("""INSERT INTO reports(token,category,title,description,location,status,created_at)
            VALUES(?,?,?,?,?,?,?)""", ('unlisted-receipt','Water','Do not display pending','Private',
            'Fictional civic square','pending','2026-12-09')).lastrowid
        con.execute("""INSERT INTO moderation_audit(report_id,actor_id,before_status,after_status,note,at)
            VALUES(?,?,?,?,?,?)""", (issue,42,'verified','in_progress','Private reviewer note','2026-12-10'))
    result = c.get(f'/issues/{issue}')
    assert result.status_code == 200
    assert 'Status timeline' in result.text and 'Work has been recorded as in progress' in result.text
    for private in ('never-share-receipt','Private report description','Private reviewer note'):
        assert private not in result.text
    assert c.get(f'/issues/{unpublished}').status_code == 404
    found = c.get('/?category=Water&status=in_progress&order=oldest').text
    assert 'Synthetic outage' in found and 'Do not display pending' not in found
    assert 'Synthetic outage' not in c.get('/?status=resolved').text


def test_form_errors_annotate_controls_and_preserve_escaped_fields():
    c = TestClient(app)
    bad = c.post('/report', data={'category':'Road','title':'<x>','description':'short','location':'A'})
    assert bad.status_code == 422
    assert 'href="#title"' in bad.text and 'id="title-error"' in bad.text
    assert 'aria-invalid="true"' in bad.text and 'value="&lt;x&gt;"' in bad.text
    assert bad.headers['cache-control'] == 'no-store'


def test_demo_seed_is_explicit_idempotent_and_keeps_pending_hidden():
    from app import seed_demo
    seed_demo()
    seed_demo()
    with db() as con:
        rows = con.execute("SELECT status,COUNT(*) FROM reports WHERE location IN ('Alder Ward','Lantern Ward','Kite Ward','Mosaic Ward') GROUP BY status").fetchall()
        assert dict(rows) == {'verified':4, 'in_progress':3, 'resolved':3, 'pending':2}
        assert con.execute("SELECT disabled FROM staff_users WHERE username='demo-seed'").fetchone()[0] == 1
    board = TestClient(app).get('/').text
    assert 'Road surface broken near Alder Lane' in board
    assert 'Leak reported near practice clinic' not in board
