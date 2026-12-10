import os
import tempfile
from pathlib import Path
from fastapi.testclient import TestClient
os.environ['APP_DB']=str(Path(tempfile.mkdtemp())/'test.sqlite3')
from app import app
from core import db

def test_submission_and_private_review():
 c=TestClient(app)
 assert c.get('/').status_code==200
 assert c.get('/').text.count('<h1>')==1
 bad=c.post('/report',data={'category':'Road','title':'bad','description':'short','location':'A'})
 assert bad.status_code==422
 valid=c.post('/report',data={'category':'Road','title':'Road surface damaged','description':'Large pothole near the intersection','location':'Central district'},follow_redirects=False)
 assert valid.status_code==303
 receipt=valid.headers['location']
 assert c.get(receipt).status_code==200
 assert 'Road surface damaged' in c.get(receipt).text
 assert 'Road surface damaged' not in c.get('/').text
 with db() as con: con.execute("UPDATE reports SET status='verified' WHERE title='Road surface damaged'")
 assert 'Road surface damaged' in c.get('/').text
 assert c.get('/track/not-found').status_code==404

def test_escape_and_cross_origin():
 c=TestClient(app)
 x=c.post('/report',data={'category':'Road','title':'<script>alert(1)</script> pothole','description':'This location has large damage','location':'Main street'},follow_redirects=False)
 assert x.status_code==303
 assert '<script>' not in c.get(x.headers['location']).text
 blocked=c.post('/report',headers={'Origin':'https://evil.test'},data={'category':'Road','title':'Invalid origin','description':'This is a test description','location':'Main street'})
 assert blocked.status_code==403

def test_public_search_filters_and_pagination():
 c=TestClient(app)
 with db() as con:
  for idx in range(22):
   con.execute('''INSERT INTO reports(token,category,title,description,location,status,created_at)
    VALUES(?,?,?,?,?,?,?)''',(
    f'searchtoken-{idx}', 'Water' if idx%2 else 'Road',
    f'Test report {idx}', 'Test infrastructure problem', 'North Accra',
    'verified', '2026-12-09'))
  con.execute('''INSERT INTO reports(token,category,title,description,location,status,created_at)
    VALUES(?,?,?,?,?,?,?)''',('searchpending','Water','Unreviewed incident','Test infrastructure problem','North Accra','pending','2026-12-09'))
  con.execute('''INSERT INTO reports(token,category,title,description,location,status,created_at)
    VALUES(?,?,?,?,?,?,?)''',('searchpercent','Water','Water 90% affected','Test infrastructure problem','North Accra','verified','2026-12-09'))
 assert 'Unreviewed incident' not in c.get('/').text
 water=c.get('/?category=Water&q=90%25')
 assert water.status_code==200 and 'Water 90% affected' in water.text
 assert 'Test report 0' not in water.text
 assert c.get('/?category=Unknown').status_code==422
 assert c.get('/?page_num=0').status_code==422
 assert c.get('/?q='+('x'*101)).status_code==422
 assert c.get('/?q=90%25').text.count('Water 90% affected')==1
 assert 'Next page' in c.get('/?category=Water').text or 'Next page' in c.get('/').text
 assert 'Previous page' in c.get('/?page_num=2').text
 assert '<script>' not in c.get('/?q=%3Cscript%3E').text


def test_large_streamed_body_rejected_and_wrong_media_type():
    from urllib.parse import urlencode
    c=TestClient(app)
    payload=urlencode({'category':'Road','title':'Flooded road in central area','description':'A large pothole causes vehicles to swerve dangerously','location':'Central district'}).encode('utf-8')
    def chunks():
        yield payload
        yield b'&filler=' + b'x' * 21000
    resp=c.post('/report', content=chunks(), headers={'Content-Type':'application/x-www-form-urlencoded'}, follow_redirects=False)
    assert resp.status_code == 413, resp.text
    resp=c.post('/report', content=b'{"hello": "world"}', headers={'Content-Type':'application/json'})
    assert resp.status_code == 415
    invalid=c.post('/report',content=b'%FF=invalid',headers={'Content-Type':'application/x-www-form-urlencoded'})
    assert invalid.status_code == 422


def test_submission_rate_limit_without_client_ip_storage():
    c=TestClient(app)
    from core import db
    with db() as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS submission_limits(client_key TEXT NOT NULL,created_at INTEGER NOT NULL)')
        conn.execute('DELETE FROM submission_limits')
    for _ in range(10):
        resp=c.post('/report',data={'category':'Road','title':'Flooded road in central area','description':'A large pothole causes vehicles to swerve dangerously','location':'Central district'},follow_redirects=False)
        assert resp.status_code == 303, resp.text
    blocked=c.post('/report',data={'category':'Road','title':'Flooded road in central area','description':'A large pothole causes vehicles to swerve dangerously','location':'Central district'},follow_redirects=False)
    assert blocked.status_code == 429
    assert blocked.headers.get('retry-after') == '3600'
    with db() as conn:
        keys=conn.execute('SELECT DISTINCT client_key FROM submission_limits').fetchall()
        assert len(keys)==1 and len(keys[0][0])==64
        assert 'testclient' not in keys[0][0]
