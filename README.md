# Community Issue Reporter

Report infrastructure problems, get a private tracking link, and publish only moderated reports.

**Status:** work-in-progress civic board preview; not ready for live production traffic. Independent open-source project; **not affiliated with or endorsed by the Government of Ghana, GGDS maintainers, or any ministry**. No government coat of arms or official institutional masthead is bundled.

## Design-system policy

Use official GGDS packages rather than a competing component library. Version initially pinned to `@ggds/css@0.5.0`. The project must distinguish its own application bugs from upstream GGDS issues. Do not use or redistribute Nana's private code.

## Performance policy

- Cold first-use lightweight routes target **≤100 KiB** transferred; interactive routes **≤150 KiB**; compressed initial JavaScript **≤40 KiB**. Measure real network loads in PRs.
- Initial routes are HTML-first with no required client JS, and heavy future features must load on demand.
- Real 3G trace, low-end phone testing, accessibility testing, security review and functional verification are release requirements.
- See `docs/performance.md` and `.github/workflows/ci.yml`.

## Roadmap / scope

Current slice does not claim full product maturity. The next tasks include authentication/permissions where appropriate, rate limiting, retention/privacy policy, reliable hosting, testing on real low-end Android phones, and monitoring.

## Run locally

```bash
python -m pip install -r requirements.txt -r requirements-dev.txt
# Required to load the genuine GGDS CSS (internet/npm access required):
npm install --ignore-scripts --no-audit --no-fund
npm run ggds:assets
uvicorn app:app --reload --port 8000
```

Open http://127.0.0.1:8000 . For local checks:

```bash
pytest -q
PYTHONPATH=. python tools/perf_budget.py
```

`ggds.min.css` is generated from the official npm package and intentionally not checked in. Without it the HTML still works, but the design system has **not** been visually verified. Real cold-cache network measurements are pending.

Never deploy the current slice as a public live service without authenticating administrators, implementing abuse/rate-limit protection, privacy controls, secure hosting, independent security review, accessibility checks and real device testing.

## Current capability

Submitting a report writes it to SQLite and returns an unguessable private tracking link. It stays hidden from the public list until an authorised staff reviewer records a decision.

The next slice is location selection, media with privacy protections and strengthening administrative review roles.

## Staff moderation (draft implementation)

This branch adds a reviewer-only web workflow at `/staff/login`. There is **no public staff registration** and **no default staff account**. An authorised operator provisions accounts on a trusted machine using:

```bash
python moderation.py add-user reviewer1 reviewer
python moderation.py add-user admin1 admin
```

Enter the long password interactively; never put passwords in CLI arguments, repository files, GitHub Actions logs, or screenshots. Staff roles are `reviewer` (can view and decide reports) and `admin` (can also inspect the full moderation audit page).

Staff sessions expire after eight hours, session tokens are stored as hashes, cookies are `HttpOnly`, `SameSite=Strict`, and `Secure` by default. POST actions check a CSRF token. Decisions require a private explanation and are written atomically to an audit table. Staff login has an attempt limit. Previously available unaudited `python app.py moderate` status updates have been removed.

**Deployment requirements:** Configure HTTPS, a stable shared SQLite database for a single-instance deployment or move to a supported shared database, a strong persistent `APP_RATE_SECRET`, secure backup and retention policies, trusted reverse-proxy configuration and explicit access controls for preview environments. Local HTTP sign-in requires deliberately setting `APP_ALLOW_INSECURE_LOCAL_COOKIES=1` on a loopback host; never enable it publicly.

**Still not production ready:** peer security audit, credential reset/rotation and staff offboarding procedures, privacy notice, spam controls, further workflow accessibility tests, mobile field testing, maintenance/recovery procedures and synthetic-only private preview verification remain outstanding.


### Official GGDS subsetting

The asset build runs the actual upstream `ggds-css-subset` tool on `app.py`, `core.py`, and `moderation.py`, generating only the GGDS CSS components used. No custom component library is shipped. `static/ggds.min.css` is a generated, ignored file.

## Submission abuse controls (first-slice only)

Public submissions currently accept **URL-encoded forms only**, with an enforced **20,000-byte streamed body limit**, at most 8 form fields and duplicate-field rejection. A per-client limiter allows up to **10 accepted submissions per hour**, returning HTTP 429 and a Retry-After header after that. Client identifiers are HMAC-hashed instead of storing raw IP addresses.

Set a long, random `APP_RATE_SECRET` consistently across workers before deploying. Do not trust client-supplied forwarded-IP headers. A shared database is required for consistent limits across instances. These basic controls are **not** a substitute for authenticated moderation, CAPTCHA/abuse detection, privacy review or a full security assessment; the application remains a work-in-progress.

## Civic board and staff queue preview

From the home page, use the status counters, title/landmark search, issue category or sort filter. Public detail pages show only public landmarks, category, current status and dated public transitions. They do not expose descriptions, receipt tokens, reviewer identities or staff notes. Reporting stays available without JavaScript; server-side field errors point to the original inputs and preserves bounded text fields. Staff can use separate status queues at `/staff/reports`, after signing in.

This is not a service for emergencies or a live government reporting channel. Use synthetic data in previews. Maps, file uploads, retention operations and physical-device performance remain separate work. Run `PYTHONPATH=. python tools/browser_smoke.py` after installing Playwright Chromium to check reflow and axe at six widths, a real HTML-form-to-receipt journey and the simulated slow-network performance budget. Browser emulation is not a physical-device or compliance result.

For a richer **isolated synthetic preview only**, call `seed_demo()` explicitly from an operator script after initializing the app. The hook is idempotent and does not run on normal app startup. It adds twelve fictional reports, a disabled review actor and synthetic audit events. Never call it against a live service database.


## Product-completion workstream (December 2026)

The branch \`chatgpt/civic-product-completion-v2\` is stacked **after** the first functional slice, input hardening, private staff moderation, and civic-board visual branch. It is for review only; it is not the published site and must not be merged into \`main\` without approval.

Additional work in this branch:

- Public community snapshot: recent *approved* issues and an HTML-only category distribution. Pending or rejected items remain private.
- Private reporter receipt with an explicit withdrawal path. Withdrawal immediately hides a report and irreversibly redacts its title, location and description; a minimal record and staff audit remain. Access to the unguessable receipt URL is bearer-authorised: **do not share or log that URL**.
- A clear privacy-information route and first-party Privacy navigation. Its current text is a preview disclosure, not a completed legal policy.
- Operator-only \`list-users\`, \`disable-user\` and \`reset-password\` commands. Disabling or rotating a password revokes existing sessions. The last active administrator cannot be disabled through this command.
- Dedicated regression tests for reporter withdrawal, public data boundaries and staff offboarding, with a visual pass for mobile and desktop.

Run the test suite and browser smoke from the parent project first. See [operator runbook](docs/operator-runbook.md) and [launch gates](docs/launch-gates.md) before attempting any deployment. The operator still needs to provide a verified data-controller contact, retention decisions, hosting, threat review, and real mobile-device results.

### Staff account lifecycle

Run on a trusted operator host with the same persistent database as the service:

\`\`\`sh
python moderation.py list-users
python moderation.py add-user USERNAME reviewer
python moderation.py add-user USERNAME admin
python moderation.py disable-user USERNAME
python moderation.py reset-password USERNAME
\`\`\`

All passwords are collected interactively; the commands do not accept password arguments. Disabled reviewers cannot sign in, and password rotations revoke all of their previous sessions.

### Data access

- \`GET /privacy\` — disclosure; incomplete until reviewed by the actual operating organisation.
- \`GET /track/{token}\` — private bearer receipt; status and private description.
- \`POST /track/{token}/withdraw\` — requires the receipt and explicit form confirmation; redacts and unpublishes the report.
- \`/staff/login\`, \`/staff/reports\`, \`/staff/audit\` — staff-only routes; no public account creation.

**Do not use this branch to take real reports before the remaining gates are satisfied.**
