"""Isolated synthetic-preview gate. Entirely disabled unless explicitly configured."""
import base64
import hmac
import os
from fastapi.responses import PlainTextResponse

def configure_preview(app, seed_demo):
    """Require HTTP Basic Auth and synthetic fixtures only in an explicit preview."""
    if os.environ.get("APP_PREVIEW_MODE") != "1":
        return
    password = os.environ.get("APP_PREVIEW_PASSWORD", "")
    staff_password = os.environ.get("APP_PREVIEW_STAFF_PASSWORD", "")
    if len(password) < 16 or len(staff_password) < 16 or password == staff_password:
        raise RuntimeError("Preview requires two separate strong environment passwords")

    # Only the deliberate preview mode can create synthetic fixtures.
    seed_demo()
    from core import db
    from moderation import create_user
    with db() as con:
        account = con.execute("SELECT id FROM staff_users WHERE username='preview-admin'").fetchone()
    if not account:
        create_user("preview-admin", staff_password, "admin")

    valid = "Basic " + base64.b64encode(("preview:" + password).encode("utf-8")).decode("ascii")

    @app.middleware("http")
    async def synthetic_preview_gate(request, call_next):
        # Never log credentials. Preview reports are fictional only.
        submitted = request.headers.get("authorization", "")
        if not hmac.compare_digest(submitted.encode("utf-8"), valid.encode("utf-8")):
            return PlainTextResponse(
                "Private synthetic preview. Use the preview username and password.",
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="Community Labs private preview", charset="UTF-8"',
                         "Cache-Control": "no-store",
                         "X-Robots-Tag": "noindex, nofollow, noarchive",
                         "Referrer-Policy": "strict-origin"},
            )
        response = await call_next(request)
        response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "strict-origin"
        return response
