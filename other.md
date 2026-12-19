# Implementation notes

## Verification log

- Backend milestone verified the deadline capture and the ₹180 and ₹480 paths through the transactional API.
- The browser SDK is pinned to `@bolna/web-call` 3.2.0. Its installed session types and official documentation were checked. API tests exercise the documented mint shape through a stub.
- All 9 Playwright checks passed. Both guided paths and browser disconnection/recovery were verified at 1440×900, 1366×768 and 390×844. Desktop and mobile screenshots were inspected. The mobile header and deadline layout were refined.
- The final Python suite has 34 passing backend and adapter checks. A Starlette TestClient dependency emitted a deprecation warning. Frontend type checking, ESLint and the production build passed.

## Provider setup

Bolna browser sessions use the official Web Call SDK, server-minted credentials and three separate agent configurations. The public HTTPS base points to the dedicated tool-only application. All provider configuration belongs in the ignored local environment.

Generated Graph Agent and Workflow files are drafts for the account owner's validation. No live credentials were configured. No calls were placed and no provider account resources were changed.
