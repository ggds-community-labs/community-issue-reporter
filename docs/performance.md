# Performance measurements

Policy: see `GGDS_PERFORMANCE_STANDARD.md` in the cross-project handoff.

## Measurements

Offline checks run `python tools/perf_budget.py`, which reports compressed static HTML/CSS bytes. These are **not** network waterfalls. The initial performance budgets remain provisional until real traces exist.

| Route | HTML+CSS gzip (local estimate) | Initial JS | 3G first useful view | Notes |
|---|---:|---:|---:|---|
| `/` | Pending CI run | 0 B | Not yet measured | Real cold-cache trace required |

## Before any public release

- [ ] Install official GGDS CSS and generate subset for used components.
- [ ] Run `@ggds/check` against public candidate (report GGDS rules applicable to independent/non-government websites separately).
- [ ] Lighthouse / WebPageTest throttled 3G with documented latency and bandwidth.
- [ ] Playwright axe and keyboard navigation checks at 320px, 375px and desktop.
- [ ] Record cold-cache transferred bytes including all initial API resources; screenshots or HAR.
- [ ] Document any budget exception and reviewer approval.

### Browser CI check

`python tools/browser_smoke.py` boots the application and uses real Chromium with an emulated 400ms round trip, ~400 kbit/s download, 4× CPU slowdown, and a 375px viewport. It asserts first heading <3 seconds, first-load encoded transfer ≤100 KiB, skip link keyboard focus and no horizontal scrolling. The profile is an approximation, not a real Ghanaian operator measurement. Record traces and field tests separately.
