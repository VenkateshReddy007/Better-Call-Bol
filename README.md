# Better Call BOL

**Three sides. One resolution.**

BOL coordinates three conversations for synthetic order BOL-104. Bolna handles speech, interruptions and tool calls. FastAPI and SQLite handle case facts, arrival estimates, quoted options, consent and simulated settlement.

## Run the demo

Use Python 3.11+ and Node 22.12+ with npm. The first launch installs dependencies and builds the frontend.

```sh
python scripts/start.py
```

Open the [presenter app](http://127.0.0.1:8000/) or the [read-only projector](http://127.0.0.1:8000/projector). Click **Unlock presenter**. If you generated a presenter token, use the private value in `.env`.

| Rehearsal | Steps and result |
| --- | --- |
| Shared preparation | Reset demo → Load customer brief → Confirm 1:00 PM deadline → Load partner facts · 12:46 → Read back options. |
| Keep the biryani | Choose **Send without starter** on Offer 1. The receipt shows one simulated ₹180 refund, ₹300 retained and a 12:56 PM estimate. |
| Audience delay | After Offer 1, click **Add 10 min**. Choose **Send without starter** on the old offer. The board shows Offer 1 superseded, the new 1:07 PM estimate and zero refund postings. Choose **Cancel full order** on Offer 2 for one simulated ₹480 refund. |

The presenter and projector can be open together. The projector refreshes approximately every second. [The two-minute script and rehearsal sheet](DEMO.md) cover the guided and three-role versions.

### Separate development servers

Start the API from the repository root in Windows PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.app.api:create_app --factory --host 127.0.0.1 --port 8000 --reload
```

On Linux or macOS, use the virtual environment's Python.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn backend.app.api:create_app --factory --host 127.0.0.1 --port 8000 --reload
```

Start the frontend in a second terminal.

```sh
npm --prefix frontend ci
npm --prefix frontend run dev
```

Open [the Vite developer server](http://127.0.0.1:5173/). Vite proxies the private API. To serve the built version, run `npm --prefix frontend run build` and restart the API.

## Verification

Run these from the repository root. Use the installed environment's Python executable if the environment is inactive.

```sh
python -m pytest -q
npm --prefix frontend run typecheck
npm --prefix frontend run lint
npm --prefix frontend run build
npm --prefix frontend exec -- playwright install chromium
python scripts/browser_test.py
```

Windows uses installed Chrome when detected. You can set `PLAYWRIGHT_CHANNEL=chrome` on other hosts. The browser runner starts an isolated API and tests both demo paths at 1440×900, 1366×768 and 390×844. Screenshots and failure traces are in `frontend/test-results`.

### Local HTTP smoke check

PowerShell example for default local mode with a fresh run at 12:45 PM. Reload the case page to see the tentative deadline.

```powershell
$bolUrl = 'http://127.0.0.1:8000'
Invoke-RestMethod "$bolUrl/healthz"
Invoke-RestMethod "$bolUrl/api/operator/local" -Method Post -SessionVariable bolSession -ContentType 'application/json' -Body '{}' | Out-Null
$bolRole = Invoke-RestMethod "$bolUrl/api/manual/session" -Method Post -WebSession $bolSession -ContentType 'application/json' -Body '{"role":"customer"}'
$bolTurn = @{ session=$bolRole.session; tool='save_fact'; command=@{
  event_id=[guid]::NewGuid().ToString(); field='deadline_in_minutes'; value='15' }}
Invoke-RestMethod "$bolUrl/api/manual" -Method Post -WebSession $bolSession -ContentType 'application/json' -Body ($bolTurn | ConvertTo-Json -Depth 4)
(Invoke-RestMethod "$bolUrl/api/case").deadline
```

Run the credential-free adapter smoke check with `python -m pytest -q tests/test_bolna.py -k copyable_schemas`. It posts each of the eight [sample tool requests](bolna/examples/tools.json) through authenticated HTTP, checks the case projection and isolates the database from the running demo. The [Bolna setup guide](bolna/README.md) covers the provider connection and tool-only tunnel checks.

## Components and boundaries

```mermaid
flowchart LR
    subgraph Private["Local presenter origin"]
        Browser["React presenter"] --> API["FastAPI operator and manual routes"]
        Viewer["Read-only projector"] --> Projection["Sanitised case projection"]
    end
    Browser -->|Explicit microphone action| SDK["Bolna Web Call SDK"]
    API -->|Server-side mint| Bolna["Bolna role agent"]
    SDK <-->|WebRTC audio| Bolna
    Bolna -->|Role secret and minted session| Tools["Tool-only HTTPS adapter"]
    API --> Case["Case commands and domain policy"]
    Tools --> Case
    Case --> Store[("SQLite")]
    Projection --> Store
```

```mermaid
stateDiagram-v2
    [*] --> GATHERING
    GATHERING --> OFFERED: eligible snapshot issued
    OFFERED --> AWAITING_CONFIRMATION: exact readback
    AWAITING_CONFIRMATION --> CHECKING: reply to spoken offer
    CHECKING --> RESOLVED: single transaction
    CHECKING --> GATHERING: re-quote required
    AWAITING_CONFIRMATION --> GATHERING: material change
    GATHERING --> CLARIFICATION: pickup reports disagree
    AWAITING_CONFIRMATION --> CLARIFICATION: pickup reports disagree
    CLARIFICATION --> GATHERING: first reporter resolves discrepancy
    CLARIFICATION --> REVIEW: unresolved
    GATHERING --> REVIEW: request or policy
    OFFERED --> REVIEW: request or policy
    AWAITING_CONFIRMATION --> REVIEW: request or policy
    CHECKING --> REVIEW: verification failure
```

Each approval enters `CHECKING` inside a short SQLite `BEGIN IMMEDIATE` transaction. It checks both clocks, the current evidence, the immutable comparison snapshot, the customer's last spoken offer and the money invariant. A successful transaction records the order update, consent, timeline, receipt and at most one positive refund. Retries replay the prior response or recover the winning receipt.

| Fictional policy | Outcome |
| --- | --- |
| Full order late and awaiting pickup | Offer full cancellation. Offer starter removal with explicit permission, an eligible ETA, verified packing/removability and all required items preserved. |
| Full order on time and awaiting pickup | Offer full basket delivery. Cancellation goes to review. |
| Kitchen unavailable | Full cancellation requires an independent rider report that pickup is pending and the platform-delay fixture flag. Other cases go to review. |
| Already collected | Human review. Automated settlement pauses. |
| Conflicting pickup reports | Freeze settlement. Ask the earliest reporting partner for one recheck. Route unresolved cases to review. |
| Evidence incomplete | Ask for the first missing fact or offer review. |
| Immediate unconditional cancellation | Eligible delayed-pickup cases receive the cancellation readback directly. Known on-time, disputed or collected reports take precedence. |
| Resolved order | Recover the recorded receipt. A late fact becomes a review note. |

ETA takes the latest of demo time, basket readiness and rider arrival, then adds two minutes for handoff and the reported travel time. Eligibility uses the confirmed deadline minus two minutes. Estimates remain fresh through story minute 10. Quotes expire at 120 wall-clock seconds. A cutoff crossing, a material change to the underlying evidence, or a cumulative estimate movement of at least three minutes can invalidate a quote.

## HTTP and environment

| Route | Access and purpose |
| --- | --- |
| GET `/healthz` | Minimal health response. |
| GET `/api/case` | Loopback sanitised projection. |
| GET `/api/operator`, POST `/api/operator/{local,login,lock}` | Private, expiring operator cookie. |
| POST `/api/manual/session`, `/api/manual` | Operator-only role harness. |
| POST `/api/demo/{reset,advance,seed-partners,delay,inject,purge}` | Operator-only, bound to the active run and event ID. |
| POST `/api/bolna/session/{role}`, `/api/bolna/end` | Operator-only SDK session creation and closure. |
| POST `/tools/{save_fact,get_options,confirm_choice,request_human}` | Bearer role auth, known correlation and active run. Only customers can request offers or confirm. |

| Variable | Purpose |
| --- | --- |
| `BOLNA_MODE` | Default `local`. Set `live` after voice setup. |
| `BOLNA_API_KEY` | Server-only Bolna mint credential. |
| `BOLNA_CUSTOMER_AGENT_ID`, `BOLNA_RESTAURANT_AGENT_ID`, `BOLNA_RIDER_AGENT_ID` | Server-picked, distinct Bolna agents. |
| `TOOL_SECRET_CUSTOMER`, `TOOL_SECRET_RESTAURANT`, `TOOL_SECRET_RIDER` | Independent tool bearer values. |
| `PUBLIC_TOOL_BASE_URL` | Public HTTPS origin for the dedicated tool app. |
| `PRESENTER_TOKEN` | Optional private token. When empty, same-origin loopback unlock is available. Generate one before any live rehearsal. |
| `DATABASE_PATH` | Shared SQLite file for the local and tool-only processes. Defaults to `.local/case.sqlite3`. Keep it outside the web root. |
| `ALLOWED_ORIGINS` | Additional explicitly allowed local operator origins, comma-separated. |

## Bolna setup

Run `python -m scripts.configure_bolna --init` to create an ignored `.env` with unique tool secrets and a presenter token. [Follow the Bolna setup guide](bolna/README.md) to expose the tool app over HTTPS, generate copyable definitions and configure the three agents.

Local development and projection work without a provider, microphone or tunnel. Provider settings, selected voices, Hindi, Graph Agent deployment and Workflow validation require account access and an authorised rehearsal. The checked provider network responses are fixtures.

## Troubleshooting and data

- **Live voice disabled.** Check live mode, the HTTPS base, distinct role identities and the tool bearer for that role. Restart both processes after changing `.env`.
- **Tool cannot find a session.** Start the call from this app. Pass the exact injected `{{case_session}}` value. A closed/reset session is rejected.
- **Microphone or credits unavailable.** Use **Role sessions and edge cases** with structured inputs. If a live call drops, reopen the role to resume case facts and request a fresh offer.
- **Backend disconnected.** The last verified view stays visible. Verify whether a receipt was committed before retrying with the same event ID. Handle urgent review with the presenter while persistence is unavailable.
- **Reset and purge.** Reset creates a fresh run and preserves test records. Purge removes local runs and receipts after operator confirmation. Bolna recordings, transcripts and metadata have separate retention and deletion controls.

The demo stores structured facts and event metadata. It keeps private reasons, phone numbers and raw transcripts out of the application, and limits partner outputs to kitchen and pickup instructions. A tool event is demo evidence of a spoken decision. Verified identity and proof of audio delivery are outside the prototype. Order changes and payment entries are simulated. The scope excludes real delivery, payment, dispatch and live transfer.
