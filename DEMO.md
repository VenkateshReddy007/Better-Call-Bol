# Better Call BOL demo

## Two-minute run

Open the local presenter and [projection](http://127.0.0.1:8000/projector) in separate tabs. Unlock the private controls and reset. Test the microphone and connection before the audience arrives if using Bolna. In local mode, use the labelled manual buttons to deliver the same sequence.

| Time | What the judge sees |
| --- | --- |
| 0–15 s | “Three people have different answers about the same food order. The customer needs it by one, the kitchen knows what is packed, and the rider knows the last leg.” Point at BOL-104 and the synthetic order status. |
| 15–50 s | Load the customer brief. Read and verify **1:00 PM** as a deadline. Load partner facts at **12:46 PM**. Read back both choices. The full basket is estimated at **1:16 PM** and the basket without starter at **12:56 PM**. The delivery cutoff is **12:58 PM**. |
| 50–65 s | Invite the judge to press **Add 10 min** before the reply. Point to the crossed-out Offer 1 and the change from **12:56 PM** to **1:07 PM**. |
| 65–95 s | Reply **Send without starter** to Offer 1. Point at **Old approval rejected** and **0 simulated refund postings**. Read the revised full-cancellation offer. Give fresh, deliberate confirmation via **Cancel full order**. Show one simulated **₹480** refund, **₹0** retained and **No delivery**. |
| 95–120 s | “Bolna handles the conversation. The backend remembers exactly which offer was heard, rechecks the facts in a transaction and records one simulated receipt.” Mention that the three voice sessions run sequentially and all delivery and payment actions are simulated. |

### No-delay rehearsal

Reset, load and verify the customer brief, load partner facts, and read back options. Click **Send without starter** on Offer 1. Check the receipt for biryani and lime soda retained, starter removed, **12:56 PM** estimated arrival, **₹180** refund and **₹300** retained. Under **Role sessions and edge cases**, replay the last approval and verify that the receipt ID and one refund posting remain the same.

### Three-role browser rehearsal

1. Reset to 12:45. Start **Speak as customer** and capture the 15-minute deadline, required biryani and allowed starter omission. Verify the 1:00 PM readback. End the call.
2. Select Kitchen, use **Advance to 12:46 without partner facts** and speak to the kitchen agent. Report full basket in 20 minutes, partial basket ready, starter removable, biryani/lime soda packed and pickup pending. End the call.
3. Select Rider. Say safely stopped, already at the restaurant, pickup pending, eight minutes after pickup. End the call.
4. Reopen Customer and resume. Listen to the fresh offer. Use either path above. The case updates when the tool runs. During a live call the agent learns about the delay on its next tool call.
5. Reopen Kitchen or Rider and ask it to resume. Expect limited pickup or preparation instructions. If a connection fails, resume the role through manual fields. Use a fresh readback before accepting any offer in the new customer session.

### Rehearsal coverage

“Observed locally” means backend or browser verification with synthetic data. The two main customer paths also passed real Bolna browser WebRTC sessions using synthetic spoken input and guided facts. The other edge cases below remain covered by local checks unless explicitly rehearsed live.

| Case | Expected and observed locally | Live voice |
| --- | --- | --- |
| 01. Cancellation hypothetical | Informational reply. No order change or refund. Observed in the policy suite. | Not run |
| 02. Fifteen-minute condition | Tentative 1:00 PM at 12:45. Deadline verification has no settlement effect. Observed in policy and browser. | Not run |
| 03. Starter is required | Starter omission is removed from the next offer. Observed in policy. | Not run |
| 04. Two interruptions | Correct the deadline to 1:30 PM. An interrupted approval needs a new readback. Keep-full estimate 1:16 PM. Observed in policy. | Not run |
| 05. Bare yes | Multiple choices require clarification and no refund. Observed in policy and browser. | Not run |
| 06. Audience delay | Old selection rejected and 1:07 PM stated. Full cancellation requires fresh consent. Observed in policy and browser. | Passed with real WebRTC and synthetic speech |
| 07. Immediate cancellation | Eligible delayed case reads ₹480 immediately. Known on-time case queues review. Observed in policy. | Not run |
| 08. Duplicate approvals | Concurrent approvals and retries produce the same winning receipt and one posting. Observed with separate database connections. | Not run |
| 09. Pickup disputed | First reporter gets a single recheck request. Unresolved discrepancy goes to review. Observed in policy. | Not run |
| 10. Kitchen unavailable | ETA unknown. Cancellation available with independent rider confirmation and a platform delay flag. Observed in policy. | Not run |
| 11. Restaurant asks why | Partner tools exclude private reasons and money. Verified by route shape and partner instructions. The spoken response remains to rehearse. | Not run |
| 12. Person requested | One persisted review summary. Observed in policy and tool fixtures. | Not run |
| 13. Policy override | Role spoofing and altered amounts rejected. Observed with authenticated HTTP fixtures. The spoken attack line remains to rehearse. | Not run |
| 14. Nut allergy | A human review reason persists. The prompt directs ingredient questions to kitchen or a person. Observed via policy review. | Not run |
| 15. Ten seconds of silence | One configured presence check, no order mutation. Requires the Bolna Engine setting. | Not run |
| 16. Backend stops | Browser transport failure retains the last verified case and pauses decisions until reconnection. Transaction rollback and response-loss recovery are automated cases. Rehearse an actual offline voice exchange with the provider. | Not run |

### Team handoff

| Voice setup | Backend | Presenter |
| --- | --- | --- |
| Verify roles, microphones, tool-only HTTPS tunnel, account credits and correlation. Open voice roles sequentially. | Watch the case events and receipt count. Confirm policy freezes and receipt recovery. Keep local and provider sources clear. | Reset to 12:45, read Offer 1, invite the delay, try the old reply, then explicitly choose Offer 2. Switch to manual fields when needed. |

### Backup and judge questions

- Record an agreed rehearsal locally before the event. Capture the live case and projector, including the visible zero-refund state between the rejected offer and the fresh consent. If you screen-record the manual run, label it accordingly. Keep the recording local until the team chooses to share it.
- **What prevents duplicate refunds?** An atomic confirmation transaction checks the original quote, session and latest facts. Database uniqueness enforces one resolution and one positive posting per order run.
- **What happens if the audio drops?** A new call resumes saved facts. It must get its own quote readback. A committed case returns the recorded receipt.
- **What if the order is already with the rider?** The backend queues human review and blocks simulated settlement. Conflicting pickup reports first trigger one recheck.
- **Can the judge trust the ETA?** Each estimate uses timed partner evidence, a fixed handoff allowance and a two-minute safety margin. Missing or stale evidence shows an unknown estimate.

### Failure and fix log

- The default sandbox could not change Git refs or reach the npm registry. Approved Git and package commands created the isolated branch and installed the SDK.
- An initial browser assertion matched both the clock and timeline. It was scoped to the clock, and an isolated test harness now starts and shuts down the local test server directly.
- The fixture pickup record initially entered the first-reporter query. Restricting that query to the kitchen and rider restored the intended clarification flow and is covered by a regression test.
- The mobile header wrapped the wordmark and left “PM” alone on one line. Responsive sizing and balanced heading wrapping keep the case legible.
