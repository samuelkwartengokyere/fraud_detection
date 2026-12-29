# FraudShield AI progress

## Current architecture
- Flask web application with SQLite (`fraud.db`)
- Existing mobile money, card, account, SMS and SIM-swap detectors remain in place
- SHAP and LIME still run on transaction and check detail pages
- New `store.py` adds audit, cases, notifications, evidence and import history without deleting `tx` or `checks`
- New `intel.py` exposes the enterprise modules used by the sidebar

## Phase 1 status
Completed:
- Light enterprise shell matching the requested dashboard layout
- Grouped sidebar, global search / command palette, theme switch, mobile menu
- Executive dashboard fed from live database counts
- Functioning pages for every sidebar item

Preserved:
- Login, CSRF, CSV upload, manual scoring, reviews
- Other fraud checks and model performance tables

## Honest limits
- Dashboard figures are the current demonstration records, not invented totals
- Authentication is still the shared local password
- PostgreSQL, multi-user RBAC, PDF/XLSX export and a service worker are later phases
- Uploaded models are validated and stored; they are not auto-activated
- Toy and sample metrics must not be reported as PaySim or production results

## Next
- Phase 2: multi-user authentication and richer transaction tabs
- Phase 3: controlled activation of validated imported models
- Keep `PROJECT_GUIDE.md` run instructions unchanged: set `ADMIN_PASSWORD`, then `python app.py`
