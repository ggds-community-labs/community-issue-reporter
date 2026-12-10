# Community Issue Reporter — completion and release gates

## Built and testable on the review branch

- [x] Real server-side report submission with bounded form payload and field validation.
- [x] Independent public board: approved-only status counts, search, filters, pagination, read-only issue timeline.
- [x] Low-cost community snapshot with approved category counts and latest moderated issues, no entry JS.
- [x] Unpredictable private receipt and accessible status display.
- [x] Receipt-based withdrawal, full title/description/landmark redaction, public unlisting.
- [x] Staff-only sign-in, password hashing, hashed sessions, CSRF, status transition audit.
- [x] Operator account provisioning, credential rotation, session revocation and reviewer offboarding.
- [x] Authenticated owner review desk with status/category filters, bounded search and pagination; owner password-rotation page invalidates all sessions.
- [x] Basic per-client throttling and malformed-form rejection.
- [x] Draft privacy-information page, runbook and regression test coverage.

These checks describe **implemented behavior**, not evidence of security certification or production readiness.

## Must be demonstrated before a human approves launch

- [ ] All GitHub Actions checks pass for the **exact latest commit**.
- [ ] Manual end-to-end test on an isolated HTTPS server with only synthetic data.
- [ ] Real low-end Android test of submit, review, filter, track and withdraw on constrained 3G.
- [ ] Full keyboard/screen-reader audit including form-error handling, login, queues, status actions and withdrawal.
- [ ] Verify ≤100 KiB cold transfer for lightweight pages or document justified exceptions, ≤40 KiB compressed entry JS, useful content within 3 s on documented simulated 3G.
- [ ] External security review: form, sessions, CSRF, proxy trust, deployment secrets, rate limiting, leakage of bearer receipt URLs, abuse and stored-content escaping.
- [ ] Durable single-writer database or managed DB with backup/restore drills, monitoring and alerting.
- [ ] Replace preview disclosure with an approved operator-specific policy: controller, contact, lawful basis, retention, deletion/backups, consent where required.
- [ ] Establish a moderation SLA, appeals/escalation procedures, accessibility statement and contingency plan.
- [ ] Human review of PR dependency stack and approval to merge/produce a public release.

## Operator decision and outstanding information

1. **Interim operator — confirmed:** The project founder will personally operate the independent prototype, serving as the initial administrator and reviewer. This does not create or imply a registered NGO, company, government partnership or legal designation. For public use, the operator must still establish a verifiable public contact, identity and applicable data-controller responsibilities.
2. **Scope of regions and reports?** Ghana nationwide or selected districts; category taxonomy and urgent-issue disclaimers.
3. **Data policy:** retention intervals, who may see original descriptions, deletion and incident-handling process.
4. **Review personnel:** One founder-admin/reviewer is accepted for the closed synthetic prototype. Before public intake, name a backup administrator or recovery contact, set a coverage/abuse-response plan and document separation of duties or compensating audit controls. No credentials in PRs or chats.
5. **Hosting:** provider and a durable storage/database/backup plan; confirm whether zero-cost limits can support it.
6. **Public domain and branding:** distinguish this independent service clearly from official government channels.
7. **Device validation:** a low-end Android phone and Ghana mobile network for the sign-off run.

Only after every launch gate has evidence should production be considered. This review stack preserves all earlier PRs and leaves \`main\` untouched.
