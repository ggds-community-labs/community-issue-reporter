# Community Issue Reporter — operator runbook (draft)

**Scope:** an independent Ghana-focused civic application. Not an official government complaint channel. This is an implementation handoff, not an approved operating policy.

## Architecture and boundaries

- Python FastAPI, HTML-first pages, GGDS CSS subsets plus small application-specific CSS, no mandatory client JavaScript.
- SQLite uses WAL and parameterised database queries. Serve **one persistent shared database** for all processes, or migrate to a properly configured managed relational database before scaling. An ephemeral serverless filesystem is NOT acceptable for storing citizen submissions.
- Public issue search and detail routes never expose pending, rejected, or withdrawn reports. Public detail excludes original report description, private receipt, usernames, reviewer notes and session tokens.
- A private receipt URL is a **bearer secret**, not a login. Anyone who receives it can view the receipt and withdraw the report. It must not be transmitted in analytics, support screenshots, Referer headers or proxy access logs.

## Required environment (no default production secrets)

- \`APP_DB\`: absolute path to persistent database on the operator-managed volume.
- \`APP_RATE_SECRET\`: strong, random, stable secret shared by all workers and retained across restarts. Never publish or log it.
- HTTPS and trusted reverse proxy configuration, including explicit trusted forwarded-host/IP handling, HSTS configured at the edge, and correct external origin in CSRF checks.
- \`APP_ALLOW_INSECURE_LOCAL_COOKIES=1\` ONLY on loopback HTTP for local tests, never on a public network.

## Interim operator (confirmed 10 December 2026)

The project founder is the sole interim operator for this **independent prototype**. The founder may perform both administrator and reviewer roles during private, synthetic-only testing. This is not an official Ghana government service and does not imply a registered legal organisation or publicly appointed data controller.

For production acceptance of real citizen reports, obtain a publishable operator identity and service contact, determine the responsible controller and data-protection obligations, document coverage for absences and potential conflicts of interest, and arrange independent security review. A second trusted administrator or recovery contact is strongly recommended before live intake. Do **not** place personal contact details or credentials in the repository.

## Operator identity and access

Create an administrator on a trusted operator host:

\`\`\`sh
python moderation.py add-user trusted-admin admin
python moderation.py list-users
# Add a separate reviewer when the actual roster expands:
# python moderation.py add-user reviewer-one reviewer
\`\`\`

Passwords are prompted via secure interactive input. Create no default or guest reviewers. The authenticated reviewer queue is at \`/staff/reports\`, role-restricted audit at \`/staff/audit\`.

For everyday password changes, sign into the authenticated review desk and open **My account** (`/staff/account`). Enter the current password and a unique replacement (12+ characters); successful rotation revokes **every existing session** and sends the operator back to staff sign-in. The administrator can review pending submissions using the queue's status, category and title/landmark filters. Queues show 20 records per page, with oldest reports accessible by paging. These are server-rendered controls that work without client JavaScript.

For immediate offboarding or suspected compromise:

\`\`\`sh
python moderation.py disable-user reviewer-one
python moderation.py reset-password trusted-admin
\`\`\`

These actions revoke sessions in the database. A command will refuse to disable the last enabled admin. To remove a compromised last admin, rotate their password, verify access, provision a second administrator, then disable the old one. Deprovision access at the infrastructure/identity layer too.

## Report lifecycle

\`pending\` → \`verified\` or \`rejected\`. A verified issue can advance to \`in_progress\`, \`resolved\`, or \`rejected\`; an in-progress issue can move to resolved or rejected. Staff transitions are validated server-side and written to the audit table in one transaction. Rejected/resolved reports are terminal for staff. The bearer receipt can **withdraw** any non-withdrawn report, including a published one; this moves it to the terminal \`withdrawn\` status and redacts three free-text fields.

Reviewer notes should describe evidence, not reproduce personal information. Never use private reports or moderation notes as analytics events.

## Safe preview workflow

1. Use a password-protected or invite-only preview separate from any production data and secrets.
2. Run only synthetic fixtures. Demo seed must be **explicit**, must not run automatically in app startup, and is not permitted against a live DB.
3. Verify a real form submission → private receipt → staff sign-in → review → public listing → state progression → withdrawal and removal.
4. Verify failed and malicious paths: unapproved content never public; CSRF and cross-site POST blocked; throttles work; unknown receipt returns 404; inactive reviewer loses access; admin audit restricted.
5. Check 320, 360, 375, 390, 430 and desktop widths; keyboard-only controls and screen-reader labels; real low-end Android on a Ghana mobile network.
6. Capture a dated 3G network trace with exact mobile viewport, transferred bytes, cache conditions, CPU throttling and performance results. Keep original logs attached to review PR.

## Backups and restoration

- Do not copy an active SQLite \`.sqlite3\` file naively while WAL is in use. Use SQLite's online backup API or controlled \`VACUUM INTO\` for consistency.
- Encrypt backups, keep them separate from the application server, restrict operator access, and document recovery-point and recovery-time objectives.
- Verify a real restoration into an isolated environment (no production override), including audit and revoked-session behavior.
- The retention schedule, deletion requests, backup expiry and incident-response process must be approved by the actual service operator. This repository **does not implement an automatic retention policy**.

## Hard blockers for public use

Verified operator identity/privacy contact and legal basis; data-controller designation; field-level privacy review and retention period; approved durable hosting, backups and recovery drill; independent security review and network boundary checks; accessible workflow testing beyond home; real 3G Android confirmation; alerting and abuse response; operational moderation staffing and response-time commitments.

Until those are resolved, the application is a functional **review candidate**, not a citizen-facing public service.
