<div align="center">

<a href="https://ibb.co/S7WCP3BT"><img src="https://i.ibb.co/QjzwfKMB/Firefly-2.png" width="176" alt="Better Call BOB logo"></a>

<h1>Better Call BOB</h1>

<strong>Three sides. One resolution.</strong>

<p>Can a ₹480 lunch still make it by one? BOB asks the customer, kitchen and rider.</p>

<a href="#bolna-ai-from-end-to-end"><img alt="Voice by Bolna AI" src="https://flat.badgen.net/badge/Voice/Bolna%20AI/145bff"></a>
<a href="bolna/graph-nodes.json"><img alt="Three role agents" src="https://flat.badgen.net/badge/Agents/3%20roles/145bff"></a>
<a href="bolna/examples/tools.json"><img alt="Eight tool bindings" src="https://flat.badgen.net/badge/Tools/8%20bindings/145bff"></a>
<a href="#choose-an-outcome"><img alt="Simulated refunds" src="https://flat.badgen.net/badge/Refunds/Simulated/087960"></a>

<p>
  <a href="#problem-statement">The problem</a> ·
  <a href="#why-us-in-2026">Why 2026</a> ·
  <a href="#choose-an-outcome"><strong>Play the case</strong></a> ·
  <a href="#system-architecture">Architecture</a> ·
  <a href="#run-locally">Run locally</a> ·
  <a href="#contributors">Team</a>
</p>

<sub>Voice AI Mixer &nbsp; / &nbsp; Bengaluru, India &nbsp; / &nbsp; 19 December 2026</sub>

</div>

## Problem statement

> **12:45 PM · Customer**
>
> “I leave at one. Cancel if it’s late. I need the biryani, but you can skip the starter.”

The customer has given a deadline and permission to leave out one item. **They haven’t agreed to cancel.** The kitchen knows what’s packed. The rider knows whether pickup has happened. Neither knows which version of the order the customer would accept.

Now imagine the kitchen adds ten minutes **between the offer and the reply**. What should “send it without the starter” mean if the food will arrive after the customer leaves?

## Why us in 2026

In the quarter ending September 2026, Swiggy’s food delivery business reported **19.8 million monthly transacting users**. Gross order value rose **17.7%** year over year to **₹10,054 crore**. [Swiggy Q2 FY27 results, page 1](https://www.swiggy.com/corporate/wp-content/uploads/2026/10/Press-release_Q2FY2027.pdf#page=1)

We chose a small window in that journey, the minutes before pickup. A kitchen can still change the basket. A customer can still change their mind. **BOB ties each spoken choice to the exact offer read back in that session**, so a later update can stop an action that no longer makes sense.

### Existing market

| Where customers go today | What they can do |
| :--- | :--- |
| [Swiggy customer care](https://www.swiggy.com/swiggy_customer_care) | Get support in the app around the clock. |
| [Zomato order support](https://www.eternal.com/policies/terms-of-service/) | Use in-app chat or track an emailed complaint by ticket number. |
| **Better Call BOB** · prototype | Ask a voice agent to check whether a specific meal can still arrive in time, hear the refund for each available choice and decide before pickup. |

These are public support channels. BOB uses a fictional order and has no connection to either platform.

## Our solution

**Order `BOL-104`** &nbsp; · &nbsp; Prepaid ₹480 &nbsp; · &nbsp; Biryani ₹250 &nbsp; / &nbsp; Starter ₹180 &nbsp; / &nbsp; Lime soda ₹50

| 👤 Customer | 🍽️ Kitchen | 🛵 Rider |
| :--- | :--- | :--- |
| “By **1 PM**. Keep the biryani.” | “The biryani and lime soda are packed. The starter needs **20 minutes**.” | “I’m safely stopped at the restaurant. Still waiting. **8 minutes** from pickup.” |

### Our approach

At **12:46 PM**, BOB compares the three reports. The demo allows two minutes for safety, so **12:58 PM** is the latest eligible arrival.

| Order choice | Estimated arrival | Simulated refund | Retained | Offer 1 |
| :--- | :--- | ---: | ---: | :--- |
| Full basket | 1:16 PM | ₹0 | ₹480 | Too late |
| **Biryani and lime soda** | **12:56 PM** | **₹180** | **₹300** | Available |
| Cancel everything | No delivery | ₹480 | ₹0 | Available |

### Choose an outcome

**You’re the customer.** Open a turn below to see what the same order can become.

<details>
<summary><strong>🟢 A &nbsp; “Send it without the starter.”</strong> &nbsp; The kitchen is ready.</summary>

The server checks that the basket still qualifies, the rider is waiting and the customer heard Offer 1. It records the choice and returns a receipt.

| Simulated receipt · Offer 1 | Result |
| :--- | :--- |
| Deliver | Biryani and lime soda by an estimated **12:56 PM** |
| Remove | Starter |
| Refund | **₹180** |
| Retain | ₹300 |

Try **Replay last approval**. The receipt ID stays the same and the refund count stays at one.

</details>

<details>
<summary><strong>🟠 B &nbsp; Add 10 minutes, then say “Send it without the starter.”</strong></summary>

**12:47 PM** · The kitchen now needs ten minutes to pack the smaller basket. It will be ready at 12:57. Two minutes for handoff and eight for travel move the estimate from ~~12:56 PM~~ to **1:07 PM**.

**Offer 1 is closed.** The old reply returns `REQUOTE_REQUIRED`. The original order is intact. **Zero refunds** have been posted.

> **BOB** &nbsp; “That would arrive at 1:07, after you leave. Would you like to cancel the full order for ₹480?”

<details>
<summary><strong>Reply to Offer 2 &nbsp; → &nbsp; “Yes, cancel the full order.”</strong></summary>

The server checks Offer 2 against the latest facts. This fresh choice produces **one simulated ₹480 refund**, ₹0 retained and no delivery. Without this second decision, the case stays open.

</details>
</details>

<details>
<summary><strong>🔵 C &nbsp; Just say “yes” after hearing both options.</strong></summary>

BOB asks which option you meant. The customer must distinguish keeping the biryani from cancelling everything. A “yes” to the earlier deadline question only confirms **1 PM**.

**Order unchanged · No receipt · No refund**

</details>

<p align="center"><a href="DEMO.md"><strong>Run the two-minute rehearsal →</strong></a> &nbsp; · &nbsp; <a href="frontend/e2e/demo.spec.ts">Inspect the browser tests</a></p>

## System architecture

**Bolna handles the conversation. FastAPI checks the decision. SQLite records the result.** Each role speaks in a separate browser session. The agents share an order through the backend and only receive the context their role needs.

```mermaid
flowchart TB
    P["Private presenter"] -->|Start a call| S["Web Call SDK"]
    P -->|Mint session| A["FastAPI · Operator API"]
    A -->|Server credential| B["Bolna · Customer, kitchen or rider"]
    S <-->|WebRTC audio| B
    B <-->|Authenticated HTTPS tools| T["FastAPI · Tool gateway"]
    P -->|Manual rehearsal| A
    A --> C["Case service"]
    T --> C
    C <-->|Check facts and offers| D["Domain rules"]
    C <-->|Atomic write| DB[("SQLite")]
    DB --> V["Sanitised case view"]
    V -->|Read only| R["Projector"]
    V --> P
    classDef voice fill:#145bff,color:#fff,stroke:#1248be
    classDef core fill:#e7efff,color:#102959,stroke:#6286ce
    classDef store fill:#dcfce7,color:#14532d,stroke:#16a34a
    class B,S voice
    class A,T,C,D core
    class DB store
```

<details>
<summary><strong>Trace a stale confirmation across the system</strong></summary>

```mermaid
sequenceDiagram
    actor C as Customer
    participant B as Bolna
    participant A as Case service
    participant DB as SQLite
    B->>A: get_options
    A-->>B: Offer 1 · 12:56 PM or cancellation
    B-->>C: Read both choices and refunds
    Note over A,DB: Kitchen adds 10 minutes at 12:47 PM
    A->>DB: Save new facts and retire Offer 1
    C->>B: Send it without the starter
    B->>A: confirm_choice on Offer 1
    A-->>B: REQUOTE_REQUIRED · No refund
    B-->>C: New ETA 1:07 PM. Cancel for ₹480?
    C->>B: Cancel the full order
    B->>A: confirm_choice on Offer 2
    A->>DB: Recheck and commit once
    DB-->>A: Receipt
    A-->>B: RESOLVED
    B-->>C: Read the simulated receipt
```

The projector can show a delay before the caller hears about it. The agent learns about the change on its next tool call. The confirmation check closes that gap.

</details>

<details>
<summary><strong>Inspect the clocks, consent checks and refund guarantee</strong></summary>

| Check | How it works |
| :--- | :--- |
| Arrival | Take the latest of story time, basket readiness and rider arrival. Add two minutes for handoff and the rider’s reported travel time. Missing evidence leaves the estimate unknown. |
| Freshness | Story time starts at 12:45 PM IST. Partner estimates older than ten story minutes need a recheck. Each offer expires after 120 real seconds. |
| Changes | A shift of at least three minutes from the original estimate, crossing the cutoff, or a material change in evidence, terms or eligibility retires the offer. |
| Consent | Check the current run, customer session, spoken offer ID and selected option inside `BEGIN IMMEDIATE`. A resumed call needs a fresh readback. |
| Settlement | Refund plus retained value must equal **48,000 paise**. The order, consent, receipt and any positive refund commit together. Database uniqueness protects against competing approvals. |

[Arrival and policy rules](backend/app/domain.py) · [Command handling](backend/app/service.py) · [Transaction and schema](backend/app/storage.py)

</details>

<details>
<summary><strong>Explore pickup disputes, safety and human review</strong></summary>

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

A moving rider ends the interview. Ingredient and allergy questions go to the kitchen or a person. A direct request for a person opens review immediately. The queue holds the evidence and open question for an operator. The prototype queues the review locally.

</details>

## Bolna AI from end to end

**Three Graph Agents · Four functions · Eight role bindings**

The customer can interrupt an offer, change the deadline and resume later. The kitchen can correct a wait time. The rider can end the interaction for safety. Bolna gives each conversation its own prompt, voice and tools. The backend keeps all three on the same order.

| Open a role | Conversation path | Permitted tools |
| :--- | :--- | :--- |
| [Customer](bolna/customer/prompt.md) | Understand the request → verify the deadline → read eligible options → confirm a named choice | [Save](bolna/customer/tools/save_fact.json) · [Compare](bolna/customer/tools/get_options.json) · [Confirm](bolna/customer/tools/confirm_choice.json) · [Review](bolna/customer/tools/request_human.json) |
| [Kitchen](bolna/restaurant/prompt.md) | Check availability → compare packing times → report pickup | [Save](bolna/restaurant/tools/save_fact.json) · [Review](bolna/restaurant/tools/request_human.json) |
| [Rider](bolna/rider/prompt.md) | Check for a safe stop → verify pickup → report travel time | [Save](bolna/rider/tools/save_fact.json) · [Review](bolna/rider/tools/request_human.json) |

### Follow one call

1. **Connect.** The operator selects **Speak as customer**. [FastAPI](backend/app/bolna.py) chooses the agent and mints a short-lived session. The [Web Call SDK](frontend/src/useVoice.ts) connects browser audio over WebRTC. The provider key stays on the server.
2. **Listen.** Bolna transcribes the caller and routes the turn through the [conversation graph](bolna/graph-nodes.json). The agent saves “fifteen minutes” with `save_fact` and reads back “1:00 PM” so the customer can correct a misheard number.
3. **Gather evidence.** The operator opens the kitchen and rider sessions in turn. Each tool call carries the injected `{{case_session}}` and a separate role credential. The backend checks both against the active run.
4. **Read the offer.** The customer returns for a fresh readback. `get_options` supplies the estimates, choices and amounts. Bolna speaks those terms. If the customer interrupts with “Actually, I need the starter,” the agent saves the correction before asking again.
5. **Close the loop.** `confirm_choice` submits the spoken offer ID and choice. The backend returns a receipt, revised terms or a review outcome. Bolna reads the result aloud. Any role can call `request_human`.

> [!NOTE]
> The [rehearsal record](DEMO.md#rehearsal-coverage) documents both customer paths over Bolna WebRTC using synthetic speech and guided partner facts. The [tool preflight workflow](bolna/workflow-preflight.json) is a validated draft. Hindi, human microphone quality and the full set of live voice edge cases still need verification.

<details>
<summary><strong>Set up live voice and check the tool tunnel</strong></summary>

From the repository root, use the same virtual environment and database as the presenter.

```sh
python -m scripts.configure_bolna --init
python -m uvicorn backend.app.api:create_tool_app --factory --host 127.0.0.1 --port 8001
```

Expose **only port 8001** through an approved HTTPS tunnel. Keep the operator and projector on loopback. Check that `GET /healthz` succeeds, `GET /api/case` returns 404 and an unauthenticated `POST /tools/save_fact` returns 401.

Set `PUBLIC_TOOL_BASE_URL`, run `python -m scripts.configure_bolna` and attach the generated role tools and prompts in the dashboard. Set the three agent IDs, server key and `BOLNA_MODE=live`. Restart both processes. Use authorized synthetic participants and check account credits and retention settings before starting a call.

[Full Bolna setup](bolna/README.md) · [SDK guide](https://www.bolna.ai/docs/developer-resources/sdks/web-call) · [Tool examples](bolna/examples/tools.json)

</details>

## Tech stack

| Layer | Technology | Open the implementation |
| :--- | :--- | :--- |
| Voice | Bolna Graph Agents, Web Call SDK, WebRTC | [Session adapter](backend/app/bolna.py) · [Voice lifecycle](frontend/src/useVoice.ts) |
| Interface | React 19, TypeScript, Vite, Lucide | [Presenter](frontend/src/Presenter.tsx) · [Case board](frontend/src/Board.tsx) |
| API | Python 3.11+, FastAPI, Pydantic, HTTPX | [Routes](backend/app/api.py) · [Contracts](backend/app/contracts.py) |
| Storage | SQLite, integer paise, transactional writes | [Schema](backend/app/storage.py) |
| Verification | pytest, Playwright, ESLint | [Policy](tests/test_policy.py) · [Bolna](tests/test_bolna.py) · [Browser](frontend/e2e/demo.spec.ts) |

## Run locally

Use **Python 3.11+** and **Node.js 22.12+** with npm. The first launch installs dependencies and builds the interface. Local mode works without a microphone, tunnel or Bolna credentials.

```sh
git clone https://github.com/VenkateshReddy007/Better-Call-Bol.git
cd Better-Call-Bol
python scripts/start.py
```

Open the [private presenter](http://127.0.0.1:8000/) and the [read-only projector](http://127.0.0.1:8000/projector) in separate tabs. The app and demo order still use the original `BOL` identifier. Select **Unlock presenter**. If you configured a presenter token, use the value in your private `.env`.

**Reset demo** → **Load customer brief** → confirm **1:00 PM** → **Load partner facts · 12:46** → **Read back options**.

Choose **Send without starter** for the first path. For the second, press **Add 10 min** before answering, submit the old choice and check that zero refunds appear. Then choose **Cancel full order** on Offer 2.

<details>
<summary><strong>Developer setup · Windows, macOS and Linux</strong></summary>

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

</details>

<details>
<summary><strong>Run the checks · pytest, Playwright and HTTP smoke tests</strong></summary>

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

**Local HTTP smoke check**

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

</details>

<details>
<summary><strong>API access and configuration</strong></summary>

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

</details>

<details>
<summary><strong>Troubleshooting, privacy and demo limits</strong></summary>

**Live voice disabled.** Check live mode, the HTTPS base, distinct role identities and the tool bearer for that role. Restart both processes after changing `.env`.

**Tool cannot find a session.** Start the call from this app. Pass the exact injected `{{case_session}}` value. A closed/reset session is rejected.

**Microphone or credits unavailable.** Use **Role sessions and edge cases** with structured inputs. If a live call drops, reopen the role to resume case facts and request a fresh offer.

**Backend disconnected.** The last verified view stays visible. Verify whether a receipt was committed before retrying with the same event ID. Handle urgent review with the presenter while persistence is unavailable.

**Reset and purge.** Reset creates a fresh run and preserves test records. Purge removes local runs and receipts after operator confirmation. Bolna recordings, transcripts and metadata have separate retention and deletion controls.

The demo stores structured facts and event metadata. It keeps private reasons, phone numbers and raw transcripts out of the application, and limits partner outputs to kitchen and pickup instructions. A tool event is demo evidence of a spoken decision. Verified identity and proof of audio delivery are outside the prototype. Order changes and payment entries are simulated. The scope excludes real delivery, payment, dispatch and live transfer.

</details>

## Contributors

<div align="center">

<strong>Rohan Chand M</strong> &nbsp; · &nbsp; <strong>Venkatesh Reddy K</strong> &nbsp; · &nbsp; <strong>Vihswas</strong>

<p><sub>Built for Voice AI Mixer 2026 in Bengaluru</sub></p>

<a href="#better-call-bob">Back to top ↑</a> &nbsp; · &nbsp; <a href="DEMO.md">Rehearse the case</a> &nbsp; · &nbsp; <a href="bolna/README.md">Connect Bolna</a>

</div>
