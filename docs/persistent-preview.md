# Protected persistent preview — proposed deployment

This branch adds an optional PostgreSQL backend while retaining local SQLite.
No data migration or production release is authorized. The original review
stack and main remain untouched.

## Required before deployment

- CI must pass both the SQLite/browser job and the separate PostgreSQL service
  job for the exact proposed commit.
- Provision a **new dedicated free PostgreSQL database** for synthetic Community
  Labs preview data. Do not attach the Pumply or SBTrees databases. A free Neon
  project is one candidate; confirm its limits and billing before provisioning.
- Use a non-production Vercel preview deployment with Vercel Authentication
  enabled, and keep the app's independent HTTP Basic preview gate and separate
  staff account enabled. Never turn off protection to make a test pass.
- Set APP_POSTGRES_URL (TLS-required hosted connection string),
  APP_PREVIEW_MODE=1, APP_PREVIEW_PASSWORD, APP_PREVIEW_STAFF_PASSWORD,
  and APP_RATE_SECRET (at least 32 random characters) in **preview-only**
  environment variables. The two passwords must differ and each be at least
  16 characters. Configure secrets directly in the provider UI, never in Git.
- Set Vercel system environment variables so VERCEL_ENV is preview.
  Hosted startup fails closed if the database or other guardrails are absent.
- Build the official GGDS CSS using npm install and npm run ggds:assets.
  Verify the generated stylesheet is included in the deployment.
- Check TLS, login cookies, origin handling, proxy rate-limits, access logs
  (bearer receipt paths must not be logged), and protected static assets.
- Test submission, moderation, tracking, withdrawal, password rotation and
  database persistence across a redeploy. Use fictional locations and reports.
- Test on a real phone, then document backup and restore. Never accept real
  citizen reports until the existing launch gates are independently cleared.

## Technical tradeoff

The PostgreSQL adapter retains fixed parameterized application SQL and uses
a transaction-scoped advisory lock for the original SQLite critical sections.
The lock intentionally serializes database operations in this low-volume
private preview; it is not the final high-throughput storage architecture.
No ephemeral file or SQLite replica is used in hosted preview mode.
The remote database must be dedicated because tables are initialized in the
default schema and fixtures are explicit preview-only startup operations.
