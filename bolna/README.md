# Bolna operator setup

The demo supports three sequential browser sessions. Choose the generated Graph Agent draft for each role, or the equivalent single-prompt agent if Graph Agents are unavailable in your account. The provider defaults to off. Use only an authorised browser rehearsal with synthetic participants and account credits approved for the test.

## Prepare the tool origin

1. From the root run `python -m scripts.configure_bolna --init` once. This creates the ignored `.env` and generates independent local operator and tool secrets.
2. Run the dedicated tool process in a second terminal with the same virtual environment, working directory and `DATABASE_PATH` as the presenter.

   ```sh
   python -m uvicorn backend.app.api:create_tool_app --factory --host 127.0.0.1 --port 8001
   ```

3. With the account owner's approved HTTPS tunnel, forward the tunnel only to `127.0.0.1:8001`. For example, run `cloudflared tunnel --url http://127.0.0.1:8001` if temporary Cloudflare tunnels are permitted at the event. Keep the presenter listener on port 8000 private and local. [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)
4. Put the assigned HTTPS origin in `PUBLIC_TOOL_BASE_URL` without a path. Run `python -m scripts.configure_bolna`. Private copies appear in `bolna/configured/<role>/tools`, alongside API-ready single-prompt and Graph Agent draft payloads. The workflow draft uses the configured origin and contains no credentials.
5. From a client that can reach the tunnel, check `GET /healthz` for `{"status":"ok"}`, `GET /api/case` for 404 and an unauthenticated `POST /tools/save_fact` for 401. Any other result requires fixing the routing or authentication before starting a call.

## Attach the three roles

| Role | Prompt and welcome | Voice starting point | Tools |
| --- | --- | --- | --- |
| Customer | [Prompt](customer/prompt.md), [English greeting](customer/welcome.txt), [Hindi greeting](customer/welcome-hi.txt) | Sarvam Bulbul v3 Ishita for Indian English and Priya for Hindi. Start at natural pace. | `save_fact`, `get_options`, `confirm_choice`, `request_human` |
| Kitchen | [Prompt](restaurant/prompt.md), [greeting](restaurant/welcome.txt) | Sarvam Bulbul v3 Ratan. Use clear pauses around readiness and pickup. | `save_fact`, `request_human` |
| Rider | [Prompt](rider/prompt.md), [greeting](rider/welcome.txt) | Sarvam Bulbul v3 Ratan. Keep the first safety question short. | `save_fact`, `request_human` |

The voice selections come from the vendor catalogue. Preview names, time readbacks and rupee amounts in your Bolna account before judging audio quality. [Sarvam speaker guidance](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/bulbul-v3-best-practices)

- **Dashboard setup.** Create a separate agent for each role. Paste its prompt and attach only its generated JSON tools in Connect tools and APIs. Set the welcome message to `{{case_welcome}}` so a browser mint supplies the selected language's approved greeting. For dashboard-only tests enter the corresponding synthetic greeting as the variable value.
- **Graph Agents.** Use [graph-nodes.json](graph-nodes.json) to create LLM nodes and intent transitions in the visual editor, with the role prompt as global instructions. Use the generated `graph-agent.json` as a v2 agent API payload where supported. The payload follows the provider graph config example. It is distinct from a dashboard export file. Validate the configured graph in the account and rehearse with the actual tool bindings. Start in `understand`, `availability` or `safety`. The close node relies on an acknowledged receipt, review, or an explicit end. Keep the server as the sole decision authority. [Bolna’s Graph Agent example](https://github.com/bolna-ai/skills/tree/main/bolna-graph-agents)
- **Model and languages.** The payload starts from the provider's graph example model. If the account flags it for migration, choose the available response and routing models in the dashboard and recheck function calls. Enable English and Hindi only on Customer. Set Deepgram Nova-3 for English and Scribe v2 Realtime for Hindi if available. Lock each call to its selected language when the account supports it.
- **Session binding.** Save the three distinct agent IDs and the Bolna API key to `.env`. Set `BOLNA_MODE=live`, restart both processes and click **Speak as…** in the local app. The browser receives a short-lived SDK credential. The backend supplies `case_session`, `case_welcome` and the synthetic order reference in provider `user_data`. The agent must copy the exact injected `{{case_session}}` into every function call. Configure each tool's role-specific bearer separately in its API parameters. A missing, literal, expired or mismatched correlation fails closed. [SDK session mint](https://www.bolna.ai/docs/developer-resources/sdks/web-call) · [Prompt variables](https://www.bolna.ai/docs/prompting/using-context) · [Function schema](https://www.bolna.ai/docs/tool-calling/custom-function-schema)
- **Connectivity smoke test.** Open a customer call from the app. At demo time 12:45, say “within fifteen minutes.” In the authenticated tool invocation check that `save_fact` gets `NEEDS_READBACK` and that the case shows **1:00 PM · tentative** with a Bolna voice source. Reply “yes” to verify the deadline. The refund count must remain zero. Use the [adapter fixtures](examples/tools.json) to compare payload shapes. If correlation cannot be passed by the account's tool runtime, the local manual path remains available.

The implementation uses `POST /web-call/session`, with the SDK's documented `/web-call/freeswitch-session` path as a compatibility endpoint if the first returns 404 or 405. It forwards a restricted SDK session payload and rejects malformed or mismatched sessions. The provided fixture reserves the provider network boundary for tests.

## Workflow preflight

Use the generated `workflow-preflight.json` as the definition for an operator-run **Tool tunnel preflight**. It checks backend health, verifies the unauthenticated tool response is 401 and ends with a separate reachable/guarded or needs-attention result. It does not include a call, campaign, message or a mutable case command with credentials.

Build it in the workflow editor with Start → API health → API auth check → End, with a second End for failed checks. To save the generated definition in a newly created workflow, use the [Save Workflow Draft API](https://www.bolna.ai/docs/api-reference/workflows/save-draft) with `{"expected_revision": current_revision, "definition": generated_definition}`. Run Validate in the dashboard. Provider execution requires a version published by the account owner. The configured dashboard workflow is saved and validated as a draft. The demo itself can use the three local HTTPS probes above without publishing a workflow.

## Rehearsal checklist

- Check the tool-only origin, startup logs, account credits and browser call concurrency before rehearsing. Close one role before starting the next. Keep outbound, campaigns, verified dialled numbers and live transfers outside the rehearsal.
- Listen with headphones. From the Engine settings try a two-word interruption threshold, 250 ms endpointing, 450 ms incremental delay, one presence check around 10 seconds, 25-second demo silence and 300-second maximum. Check which settings your selected transcriber supports. Try “Stop,” “Wait” and “Hold” in the voice rehearsal. Enable noise cancellation if available. [Bolna engine settings](https://www.bolna.ai/docs/agent-setup/engine-tab)
- Confirm account-specific tool timeout, recording and retention policies, language availability, browser capacity and any constraints on verified numbers with the account owner. Keep SDK transcripts off. Record only agreed synthetic rehearsal audio.
- Check both paths in [DEMO.md](../DEMO.md). If a role cannot connect, close the attempt and enter that role's report using manual controls. The projector shows the actual source. Preserve the backend's captured facts and re-read the customer's offer in the resumed session.
- A backend outage can leave a handoff pending. Verify the receipt first, then retry an identical command once. Only an acknowledged queue event justifies saying a review was queued.

The three Graph Agents and the tool preflight Workflow were validated in the authorised dashboard. Both customer paths passed live browser WebRTC tests with synthetic spoken input and guided facts. The Workflow remains a validated draft. Hindi, human microphone quality and full edge-case voice coverage remain unverified. The local schema generation and stubbed HTTP paths are covered by tests.
