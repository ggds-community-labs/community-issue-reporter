# Community Issue Reporter

Report infrastructure problems, get a private tracking link, and publish only moderated reports.

**Status:** work-in-progress first vertical slice; not ready for live production traffic. Independent open-source project; **not affiliated with or endorsed by the Government of Ghana, GGDS maintainers, or any ministry**. No government coat of arms or official institutional masthead is bundled.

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

Submitting a report writes it to SQLite and returns an unguessable private tracking link. It stays hidden from the public list until an operator moderates it through the CLI:

```bash
python app.py moderate 1 verified
```

The next slice is location selection, media with privacy protections, proper identity and administrative review roles.

### Official GGDS subsetting

The asset build runs the actual upstream `ggds-css-subset` tool on `app.py` and `core.py`, generating only the GGDS CSS components used. No custom component library is shipped. `static/ggds.min.css` is a generated, ignored file.

## Submission abuse controls (first-slice only)

Public submissions currently accept **URL-encoded forms only**, with an enforced **20,000-byte streamed body limit**, at most 8 form fields and duplicate-field rejection. A per-client limiter allows up to **10 accepted submissions per hour**, returning HTTP 429 and a Retry-After header after that. Client identifiers are HMAC-hashed instead of storing raw IP addresses.

Set a long, random `APP_RATE_SECRET` consistently across workers before deploying. Do not trust client-supplied forwarded-IP headers. A shared database is required for consistent limits across instances. These basic controls are **not** a substitute for authenticated moderation, CAPTCHA/abuse detection, privacy review or a full security assessment; the application remains a work-in-progress.
