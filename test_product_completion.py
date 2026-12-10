"""Regression gates for the first complete civic product pass.

No live people, locations, emails or ministry records are used.
"""
import re
import secrets

import pytest
from fastapi.testclient import TestClient

from app import app
from core import db
from moderation import create_user, disable_user, list_users, reset_password, verify_password


def test_public_snapshot_and_transparent_privacy_page():
    client = TestClient(app)
    home = client.get("/")
    assert home.status_code == 200
    assert "What is being reported" in home.text
    assert "Recently reviewed" in home.text
    assert '<progress aria-label="Road public reports"' in home.text
    assert "data and privacy" not in home.text  # text is linked as "privacy information"
    assert 'href="/privacy"' in home.text
    privacy = client.get("/privacy")
    assert privacy.status_code == 200
    assert "not an emergency" in home.text.lower()
    assert "data controller" in privacy.text.lower()
    assert "before real launch" in privacy.text.lower()


def test_private_owner_can_withdraw_and_redact_even_after_verification():
    client = TestClient(app)
    unique = secrets.token_hex(7)
    title = "Fictional streetlight " + unique
    with db() as connection:
        connection.execute("DELETE FROM submission_limits")
    report = client.post("/report", data={
        "category": "Streetlight", "title": title,
        "description": "Clearly invented lamp issue at an invented junction " + unique,
        "location": "Fictional Lamp Square " + unique,
    }, follow_redirects=False)
    assert report.status_code == 303, report.text
    receipt = report.headers["location"]
    token = receipt.rsplit("/", 1)[-1]
    assert len(token) >= 32
    assert title in client.get(receipt).text
    assert title not in client.get("/").text

    with db() as connection:
        row = connection.execute("SELECT id FROM reports WHERE token=?", (token,)).fetchone()
        assert row
        issue_id = row["id"]
        connection.execute("UPDATE reports SET status='verified' WHERE id=?", (issue_id,))
        reviewer_id = connection.execute(
            "INSERT INTO staff_users(username,password_hash,role,disabled) VALUES(?,?,?,?)",
            ("privacy-reviewer-" + unique, "test-only-disabled", "reviewer", 1)
        ).lastrowid
        connection.execute("""INSERT INTO moderation_audit
            (report_id,actor_id,before_status,after_status,note,at)
            VALUES(?,?,?,?,?,?)""",
            (issue_id, reviewer_id, "pending", "verified",
             "Private review note mentions " + unique, "2026-12-10T10:00:00+00:00"))

    assert title in client.get("/").text
    assert client.get(f"/issues/{issue_id}").status_code == 200

    refused = client.post(receipt + "/withdraw", data={"unexpected": "value"}, follow_redirects=False)
    assert refused.status_code == 422
    cross_origin = client.post(receipt + "/withdraw", data={"confirm":"withdraw"},
                               headers={"Origin":"https://forged.example"},follow_redirects=False)
    assert cross_origin.status_code == 403
    withdrawn = client.post(receipt + "/withdraw", data={"confirm":"withdraw"},
                            follow_redirects=False)
    assert withdrawn.status_code == 303
    assert withdrawn.headers["location"] == receipt
    assert client.get(f"/issues/{issue_id}").status_code == 404
    assert title not in client.get("/").text
    view = client.get(receipt)
    assert view.status_code == 200
    assert "Report withdrawn" in view.text
    assert title not in view.text
    assert unique not in view.text
    with db() as connection:
        row = connection.execute(
            "SELECT status,title,description,location FROM reports WHERE id=?", (issue_id,)).fetchone()
        assert row["status"] == "withdrawn"
        assert row["title"] == "Withdrawn by reporter"
        assert row["description"] == "[redacted]"
        assert row["location"] == "[redacted]"
        history = connection.execute(
            "SELECT before_status,after_status,note FROM moderation_audit WHERE report_id=?",
            (issue_id,)
        ).fetchone()
        assert history["before_status"] == "pending"
        assert history["after_status"] == "verified"
        assert history["note"] == "[redacted on withdrawal]"


    repeat = client.post(receipt + "/withdraw", data={"confirm":"withdraw"}, follow_redirects=False)
    assert repeat.status_code == 303


def test_operator_offboarding_and_rotation_invalidate_live_staff_sessions():
    from moderation import staff
    with db() as connection:
        connection.execute("DELETE FROM staff_sessions")
        connection.execute("DELETE FROM staff_login_failures")
        connection.execute("DELETE FROM staff_users")
    create_user("civic-admin-one", "first-administrator-password-2026", "admin")
    create_user("civic-admin-two", "second-administrator-password-2026", "admin")
    create_user("civic-reviewer", "original-reviewer-password-2026", "reviewer")
    roster = list_users()
    assert len(roster) == 3
    assert all(row["disabled"] == 0 for row in roster)

    client = TestClient(app, base_url="https://testserver")
    sign_in = client.get("/staff/login")
    csrf = re.search(r'name="csrf" value="([^"]+)"', sign_in.text).group(1)
    response = client.post("/staff/login", data={"csrf":csrf, "username":"civic-reviewer",
                          "password":"original-reviewer-password-2026"}, follow_redirects=False)
    assert response.status_code == 303
    assert client.get("/staff/reports").status_code == 200
    disable_user("civic-reviewer")
    assert client.get("/staff/reports").status_code == 401
    with db() as connection:
        assert connection.execute("""SELECT COUNT(*) FROM staff_sessions s JOIN staff_users u
            ON u.id=s.user_id WHERE u.username='civic-reviewer'""").fetchone()[0] == 0

    reset_password("civic-admin-one", "rotated-administrator-password-2026")
    with db() as connection:
        stored = connection.execute("SELECT password_hash FROM staff_users WHERE username='civic-admin-one'").fetchone()[0]
    assert verify_password("rotated-administrator-password-2026", stored)
    assert not verify_password("first-administrator-password-2026", stored)
    disable_user("civic-admin-two")
    with pytest.raises(ValueError, match="last enabled administrator"):
        disable_user("civic-admin-one")
    assert [u for u in list_users() if u["username"] == "civic-reviewer"][0]["disabled"] == 1


def test_explicit_synthetic_preview_gates_every_route(monkeypatch):
    import base64
    from fastapi import FastAPI
    from preview import configure_preview
    demo_app = FastAPI()
    demo_app.add_api_route("/demo", lambda: {"kind": "synthetic"}, methods=["GET"])
    calls = []
    monkeypatch.setenv("APP_PREVIEW_MODE", "1")
    monkeypatch.setenv("APP_PREVIEW_PASSWORD", "private-preview-passphrase-for-tests")
    monkeypatch.setenv("APP_PREVIEW_STAFF_PASSWORD", "private-reviewer-passphrase-for-tests")
    configure_preview(demo_app, lambda: calls.append("seeded"))
    assert calls == ["seeded"]
    client = TestClient(demo_app)
    denied = client.get("/demo")
    assert denied.status_code == 401
    assert "WWW-Authenticate" in denied.headers
    auth = base64.b64encode(b"preview:private-preview-passphrase-for-tests").decode()
    allowed = client.get("/demo", headers={"Authorization": "Basic " + auth})
    assert allowed.status_code == 200
    assert allowed.json()["kind"] == "synthetic"
    assert allowed.headers.get("X-Robots-Tag") == "noindex, nofollow, noarchive"
    with db() as connection:
        user = connection.execute(
            "SELECT role FROM staff_users WHERE username='preview-admin'").fetchone()
        assert user and user["role"] == "admin"
