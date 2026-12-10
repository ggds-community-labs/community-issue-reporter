"""Hosted configuration guardrails and transaction rollback regression."""
import os
import secrets
import pytest
from core import db, validate_hosted_environment
from postgres_store import Row


def test_hosted_preview_fails_closed(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "production")
    with pytest.raises(RuntimeError, match="Only protected preview"):
        validate_hosted_environment()
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.delenv("APP_PREVIEW_MODE", raising=False)
    with pytest.raises(RuntimeError, match="synthetic-only"):
        validate_hosted_environment()
    monkeypatch.setenv("APP_PREVIEW_MODE", "1")
    monkeypatch.delenv("APP_POSTGRES_URL", raising=False)
    with pytest.raises(RuntimeError, match="dedicated PostgreSQL"):
        validate_hosted_environment()
    monkeypatch.setenv("APP_POSTGRES_URL", "postgresql://example.invalid/test")
    monkeypatch.setenv("APP_RATE_SECRET", "short")
    with pytest.raises(RuntimeError, match="persistent rate secret"):
        validate_hosted_environment()
    monkeypatch.setenv("APP_RATE_SECRET", "x" * 32)
    monkeypatch.setenv("APP_ALLOW_INSECURE_LOCAL_COOKIES", "1")
    with pytest.raises(RuntimeError, match="Insecure cookies"):
        validate_hosted_environment()
    monkeypatch.delenv("APP_ALLOW_INSECURE_LOCAL_COOKIES")
    validate_hosted_environment()


def test_postgres_row_compatible_with_existing_views():
    row = Row(("pending", 3), ("status", "count"))
    assert row[0] == row["status"] == "pending"
    assert dict(row) == {"status": "pending", "count": 3}
    assert dict([row]) == {"pending": 3}


def test_database_rollback_and_reopen():
    from app import app  # initialize tables before access
    token = secrets.token_urlsafe(24)
    sql = "INSERT INTO reports(token,category,title,description,location,status,created_at) VALUES(?,?,?,?,?,?,?)"
    args = (token, "Road", "Synthetic rollback check", "Fictional test only", "Demo ward", "pending", "2026-12-10")
    with pytest.raises(RuntimeError, match="rollback"):
        with db() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute(sql, args)
            raise RuntimeError("rollback")
    with db() as con:
        assert con.execute("SELECT id FROM reports WHERE token=?", (token,)).fetchone() is None
    with db() as con:
        rid = con.execute(sql, args).lastrowid
        assert rid is not None
    with db() as con:
        assert con.execute("SELECT id FROM reports WHERE token=?", (token,)).fetchone()[0] == rid
        con.execute("DELETE FROM reports WHERE token=?", (token,))
