"""Owner-operated review desk: pagination, privacy boundaries and account rotation."""
import re
import secrets
from datetime import datetime, timezone
from urllib.parse import urlencode

from fastapi.testclient import TestClient

from app import app
from core import db
from moderation import create_user


def operator_client(username):
    password = "current-operator-test-passphrase-2026"
    create_user(username, password, "admin")
    client = TestClient(app, base_url="https://testserver")
    response = client.get("/staff/login")
    csrf = re.search(r'name="csrf" value="([^"]+)"', response.text).group(1)
    signed = client.post("/staff/login",
                         data={"username": username, "password": password, "csrf": csrf},
                         follow_redirects=False)
    assert signed.status_code == 303
    with db() as connection:
        token = connection.execute("""SELECT s.csrf FROM staff_sessions s
          JOIN staff_users u ON u.id=s.user_id WHERE u.username=?
          ORDER BY s.expires DESC LIMIT 1""", (username,)).fetchone()
    assert token
    return client, password, token["csrf"]


def test_owner_queue_filtering_and_pagination():
    unique = secrets.token_hex(5)
    client, _, _ = operator_client("ownerq-" + unique)
    with db() as connection:
        for n in range(24):
            connection.execute("""INSERT INTO reports
                (token,category,title,description,location,status,created_at)
                VALUES(?,?,?,?,?,?,?)""",
                (secrets.token_urlsafe(24), "Road", f"Civic Queue {unique} {n:02}",
                 "Test-only example with no actual people or address",
                 "Imaginary Market", "pending", datetime.now(timezone.utc).isoformat()))
        connection.execute("""INSERT INTO reports
            (token,category,title,description,location,status,created_at)
            VALUES(?,?,?,?,?,?,?)""",
            (secrets.token_urlsafe(24), "Road", f"Civic Queue {unique} SECRET",
             "Unpublished private test issue", "Imaginary Market",
             "rejected", datetime.now(timezone.utc).isoformat()))
    params = {"status": "pending", "category": "Road", "q": "Civic Queue " + unique}
    page_one = client.get("/staff/reports?" + urlencode(params))
    assert page_one.status_code == 200, page_one.text
    assert "Community review desk" in page_one.text
    assert "24 pending reports matching" in page_one.text
    assert "Page 1 of 2" in page_one.text
    assert f"Civic Queue {unique} 23" in page_one.text
    assert f"Civic Queue {unique} 00" not in page_one.text
    assert f"Civic Queue {unique} SECRET" not in page_one.text
    assert "Next page" in page_one.text
    assert 'name="q"' in page_one.text
    assert "My account" in page_one.text

    page_two = client.get("/staff/reports?" + urlencode({**params, "page_num": 2}))
    assert page_two.status_code == 200
    assert "Page 2 of 2" in page_two.text
    assert f"Civic Queue {unique} 00" in page_two.text
    assert "Previous page" in page_two.text

    for query in ("status=wrong", "category=Secret", "page_num=0", "page_num=10001",
                  "q=" + ("a" * 81)):
        assert client.get("/staff/reports?" + query).status_code == 422
    public = TestClient(app).get("/?q=Civic%20Queue%20" + unique)
    assert public.status_code == 200
    assert f"Civic Queue {unique} 00" not in public.text


def test_owner_can_rotate_password_and_log_out_every_device():
    username = "ownerp-" + secrets.token_hex(5)
    client1, password, csrf = operator_client(username)
    client2 = TestClient(app, base_url="https://testserver")
    csrf2page = client2.get("/staff/login")
    nonce = re.search(r'name="csrf" value="([^"]+)"', csrf2page.text).group(1)
    login2 = client2.post("/staff/login",
                          data={"username": username, "password": password, "csrf": nonce},
                          follow_redirects=False)
    assert login2.status_code == 303
    page = client1.get("/staff/account")
    assert page.status_code == 200
    assert "Protect your account" in page.text
    assert "Change password" in page.text
    assert client2.get("/staff/reports").status_code == 200
    new_password = "brand-new-test-operator-passphrase-2026"
    form = {"csrf": csrf, "current": password, "new": new_password,
            "confirm": new_password}
    assert client1.post("/staff/account/password",
                        data={**form, "csrf": "bad"}, follow_redirects=False).status_code == 403
    assert client1.post("/staff/account/password",
                        data={**form, "current": "wrong-password"}, follow_redirects=False).status_code == 403
    assert client1.post("/staff/account/password",
                        data={**form, "confirm": "does-not-match"}, follow_redirects=False).status_code == 422
    change = client1.post("/staff/account/password", data=form, follow_redirects=False)
    assert change.status_code == 303
    assert change.headers["location"].startswith("/staff/login")
    assert client1.get("/staff/reports").status_code == 401
    assert client2.get("/staff/reports").status_code == 401
    with db() as connection:
        sessions = connection.execute("""SELECT COUNT(*) FROM staff_sessions s
            JOIN staff_users u ON u.id=s.user_id WHERE u.username=?""",
            (username,)).fetchone()[0]
        assert sessions == 0
    form_page = client1.get("/staff/login")
    token = re.search(r'name="csrf" value="([^"]+)"', form_page.text).group(1)
    old = client1.post("/staff/login",
                       data={"username": username, "password": password, "csrf": token},
                       follow_redirects=False)
    assert old.status_code == 401
    form_page = client1.get("/staff/login")
    token = re.search(r'name="csrf" value="([^"]+)"', form_page.text).group(1)
    new_login = client1.post("/staff/login",
                             data={"username": username, "password": new_password, "csrf": token},
                             follow_redirects=False)
    assert new_login.status_code == 303
