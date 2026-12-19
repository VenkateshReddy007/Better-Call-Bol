# Better Call BOL project memory

The master specification is Better_Call_BOL_Codex_Prompt.txt. The project uses synthetic order BOL-104 and simulated settlement throughout. The working branch and only push destination is Rohan.

- [x] Launch the local case, SQLite persistence and authenticated tools.
- [x] Verify both offer and confirmation paths alongside review handoff.
- [x] Implement the three Bolna role adapters and produce configuration assets.
- [x] Run policy, API and browser checks. Rehearse the local demo and document the live steps.

## Decisions

- The feature guide PDF was absent from the repository. The provided specification governs.
- The demo opens at 12:45 PM IST on 19 December 2026. Quote expiry uses a separate server clock.
- Browser and manual role sessions share deterministic business commands. A private operator session controls the demo.
- Story orders and money postings are synthetic. Bolna browser calls are an explicit operator action with configured credentials.
- The optional Bolna Workflow is a tool tunnel preflight. Agent Graphs handle each role's conversation stages. The transaction and consent checks stay in the backend.

## Handoff

The app startup command is `python scripts/start.py`. Use README.md for verification, DEMO.md for the presenter sequence, and bolna/README.md for account and tunnel setup. The three Graph Agents and the tool preflight Workflow were configured and validated in the authorised Bolna account. Both customer demo paths passed live browser WebRTC rehearsal with synthetic spoken input. The Workflow remains a validated draft. Multilingual quality and provider silence behavior still need separate rehearsal.
