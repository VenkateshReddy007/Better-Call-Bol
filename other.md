# Implementation notes

## Verification log

- Backend milestone verified the deadline capture and the ₹180 and ₹480 paths through the transactional API.
- The browser SDK is pinned to `@bolna/web-call` 3.2.0. Its installed session types and official documentation were checked. API tests exercise the documented mint shape through a stub.
- All 9 Playwright checks passed. Both guided paths and browser disconnection/recovery were verified at 1440×900, 1366×768 and 390×844. Desktop and mobile screenshots were inspected. The mobile header and deadline layout were refined.
- The Python suite has 35 passing backend and adapter checks after the live voice fixes. A Starlette TestClient dependency emitted a deprecation warning. Frontend type checking, ESLint and the production build passed.

## Provider setup

Bolna browser sessions use the official Web Call SDK, server-minted credentials and three separate agent configurations. The public HTTPS base points to the dedicated tool-only application. All provider configuration belongs in the ignored local environment.

The three Graph Agents were configured and validated in the authorised Bolna dashboard. The tool preflight Workflow was built and validated as a draft. Its health and unauthenticated tool probes returned 200 and 401 from the dashboard. The tool secrets are private local configuration and are excluded from Git.

Live browser rehearsals used the real Bolna WebRTC SDK and synthetic speech injected into the browser microphone. The presenter supplied guided customer and partner facts for both customer paths. The no-delay path posted one ₹180 simulated refund with a 12:56 PM ETA. The delay path rejected the stale approval with zero postings, read back the revised offer and posted one ₹480 simulated refund after fresh consent. Browser microphone quality and Hindi remain unverified. A temporary HTTPS tunnel must remain online for voice tools to reach the backend.
