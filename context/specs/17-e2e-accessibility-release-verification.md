# Unit 17 — End-to-End Role, Accessibility, and Release Verification

## Objective
Provide repeatable, automated end-to-end role journey coverage, frontend route/responsive/accessibility verification, and a clean-environment release checklist proving all 18 EAICS units satisfy core functional, security, and operational invariants without unverified claims.

## Scope
1. **Cross-Role End-to-End & Security Matrix (`tests/test_unit17_e2e_release.py`)**:
   - Exercises all 8 human roles (`customer`, `cs_agent`, `complaint_officer`, `supervisor`, `knowledge_manager`, `qa_analyst`, `management`, `admin`) across their primary journeys in a single tenant-isolated flow.
   - Verifies unauthorized access rejection (`401` unauthenticated, `403` cross-role), RBAC-05 (`admin` denied conversation/audit access), secret-safe responses, LangGraph orchestration invariants, and `/healthz` + `/readyz` operational smoke checks.
2. **Frontend Route, Responsive & Accessibility Verification (`web-workspace/tests/release-accessibility.test.js`)**:
   - Verifies every route in `web-workspace/src/routes.js` maps to a real `page` component (no remaining `unit:` placeholders).
   - Verifies responsive `@media` breakpoints in `shell.css` and `workspace.css`, plus semantic landmarks (`<nav>`, `<main>`, `<header>`) and keyboard/focus accessibility affordances.
3. **Repeatable Release Verification Runner & Checklist (`scripts/verify_release.py` & `context/release-checklist.md`)**:
   - Provides a single reproducible verification command and documented release checklist covering clean SQLite database testing, core regression suites, Unit 10–17 test suites, frontend Vite production build, and workspace test suite.

## Verification
- Execute `tests/test_unit17_e2e_release.py` alongside Unit 10–16 suites and mandatory regression suites (`tests/test_agent_graph.py`, `tests/test_customer_complaints.py`, `tests/test_sla_outbox.py`).
- Execute `npm --prefix web-workspace run build` and `npm --prefix web-workspace run test:workspace` (including `release-accessibility.test.js`).
