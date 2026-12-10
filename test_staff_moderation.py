"""Role and CSRF regression tests for private moderation."""
import re
import secrets
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app import app
from core import db
from moderation import create_user


@pytest.fixture
def setup():
    with db() as con:
        con.execute("DELETE FROM moderation_audit")
        con.execute("DELETE FROM staff_sessions")
        con.execute("DELETE FROM staff_login_failures")
        con.execute("DELETE FROM staff_users")
    create_user("reviewer", "reviewer-password-long-2026", "reviewer")
    create_user("administrator", "administrator-password-long", "admin")
    with db() as con:
        report = con.execute("""INSERT INTO reports
          (token,category,title,description,location,status,created_at)
          VALUES(?,?,?,?,?,?,?)""",
          (secrets.token_urlsafe(24), "Road", "Damaged pedestrian bridge",
           "Several dangerous holes in the walkway",
           "Central market", "pending", datetime.now(timezone.utc).isoformat()))
        rid = report.lastrowid
    return rid


def sign_in(client, username="reviewer", password="reviewer-password-long-2026"):
    response = client.get("/staff/login")
    assert response.status_code == 200
    csrf = re.search(r'name="csrf" value="([^"]+)"', response.text).group(1)
    return client.post("/staff/login", data={"username":username, "password":password,
                       "csrf":csrf}, follow_redirects=False)


def csrf_for_user(username):
    with db() as con:
        row = con.execute("""SELECT s.csrf FROM staff_sessions s
          JOIN staff_users u ON u.id=s.user_id WHERE u.username=?""",
          (username,)).fetchone()
    assert row
    return row["csrf"]


def test_private_review_requires_login(setup):
    rid = setup
    client = TestClient(app, base_url="https://testserver")
    assert client.get("/staff/reports").status_code == 401
    assert client.get("/staff/audit").status_code == 401
    assert client.get(f"/staff/reports/{rid}").status_code == 401
    assert client.post(f"/staff/reports/{rid}/decision",
                       data={"status":"verified", "note":"Checked in person"}).status_code == 401
    assert "Damaged pedestrian bridge" not in client.get("/").text
    assert client.post("/staff/login",
                       data={"username":"reviewer","password":"x"}).status_code == 403


def test_reviewer_login_approval_audit_and_csrf(setup):
    rid=setup
    client=TestClient(app, base_url="https://testserver")
    response=sign_in(client)
    assert response.status_code == 303
    cookie = response.headers["set-cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie and "samesite=strict" in cookie.lower()
    assert client.get("/staff/reports").status_code == 200
    assert client.get("/staff/audit").status_code == 403
    assert "Several dangerous holes" in client.get(f"/staff/reports/{rid}").text
    token = csrf_for_user("reviewer")
    refused=client.post(f"/staff/reports/{rid}/decision",
          data={"status":"verified","note":"Reviewed and confirmed","csrf":"bad"}, follow_redirects=False)
    assert refused.status_code == 403
    good=client.post(f"/staff/reports/{rid}/decision",
          data={"status":"verified","note":"Reviewed and confirmed","csrf":token}, follow_redirects=False)
    assert good.status_code == 303
    assert "Damaged pedestrian bridge" in client.get("/").text
    with db() as con:
        audit=con.execute("SELECT before_status,after_status,note FROM moderation_audit WHERE report_id=?",(rid,)).fetchone()
    assert (audit["before_status"],audit["after_status"]) == ("pending","verified")
    backwards=client.post(f"/staff/reports/{rid}/decision",
          data={"status":"pending","note":"Attempted rollback status","csrf":token}, follow_redirects=False)
    assert backwards.status_code == 409
    assert client.post("/staff/logout",data={"csrf":"bad"},follow_redirects=False).status_code == 403
    assert client.post("/staff/logout",data={"csrf":token},follow_redirects=False).status_code == 303
    assert client.get("/staff/reports").status_code == 401


def test_admin_only_audit_and_expired_session(setup):
    client=TestClient(app,base_url="https://testserver")
    assert sign_in(client,"administrator","administrator-password-long").status_code == 303
    assert client.get("/staff/audit").status_code == 200
    with db() as con:
        con.execute("UPDATE staff_sessions SET expires=0")
    assert client.get("/staff/audit").status_code == 401


def test_wrong_password_attempts_are_limited(setup):
    client=TestClient(app,base_url="https://testserver")
    for _ in range(5):
        assert sign_in(client,password="not-the-password").status_code == 401
    blocked=sign_in(client)
    assert blocked.status_code == 429
    assert blocked.headers.get("retry-after") == "900"


def test_cross_origin_decisions_blocked(setup):
    rid=setup
    client=TestClient(app,base_url="https://testserver")
    assert sign_in(client).status_code == 303
    csrf=csrf_for_user("reviewer")
    cross=client.post(f"/staff/reports/{rid}/decision",
          data={"status":"verified","note":"This is not a valid origin","csrf":csrf},
          headers={"Origin":"https://attacker.invalid"},follow_redirects=False)
    assert cross.status_code == 403
