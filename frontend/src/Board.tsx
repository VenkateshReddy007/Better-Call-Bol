import {
  ArrowDownToLine, ArrowRight, Check, CircleAlert, Clock3, History, PackageCheck, ReceiptText,
  Store, Truck, UserRound,
} from "lucide-react";
import type { Case, CaseState, Fact, Offer, Role, TimelineEvent } from "./api";
import { roles } from "./api";

export const roleLabels: Record<Role, string> = { customer: "Customer", restaurant: "Kitchen", rider: "Rider" };
export const roleIcons = { customer: UserRound, restaurant: Store, rider: Truck };
const states: Record<CaseState, string> = {
  GATHERING: "Gathering facts", OFFERED: "Offer ready", AWAITING_CONFIRMATION: "Awaiting confirmation",
  CHECKING: "Checking approval", CLARIFICATION: "Pickup recheck", REVIEW: "Human review", RESOLVED: "Resolved",
};

const names: Record<string, string> = {
  arrival_wait: "Rider arrival", travel_minutes: "Travel after pickup", full_wait: "Full basket ready",
  partial_wait: "Without starter ready", removable: "Starter removable", packed: "Packed items",
  deadline: "Deadline", deadline_confirmed: "Deadline verified", must_have: "Must include",
  allow_omit: "May remove", no_substitution: "No substitutions", pickup: "Pickup",
  unreachable: "Kitchen unavailable", safe: "Safely stopped",
};

const reasons: Record<string, string> = {
  ETA_CROSSED_CUTOFF: "Estimate crossed the safety cutoff",
  EVIDENCE_CHANGED: "Required evidence changed",
  ETA_CHANGED: "Estimate moved by at least 3 minutes",
  QUOTE_EXPIRED: "120-second offer expired",
  AMOUNT_CHANGED: "Amounts changed",
  DEADLINE_CHANGED: "Deadline changed",
  PICKUP_CHANGED: "Pickup status changed",
  CASE_RESOLVED: "Case resolved",
  COMMITTED: "Confirmed",
  PICKUP_DISPUTED: "Pickup reports disagree",
  ALREADY_COLLECTED: "Order already collected",
  ON_TIME_CANCEL_REVIEW: "Full order is on time",
  KITCHEN_UNREACHABLE: "Kitchen unavailable",
  CUSTOMER_REQUEST: "A person was requested",
  PICKUP_UNRESOLVED: "Pickup could not be verified",
  ALLERGY: "Ingredient or allergy question",
  EMERGENCY: "Urgent human review",
  BACKEND_FAILURE: "Verification failed",
  REVIEW_QUEUED: "Human review queued",
  SESSION_ENDED: "Role session ended",
};

export function title(text: string) {
  return text.replaceAll("_", " ").replace(/^./, (first) => first.toUpperCase());
}

const reasonLabel = (reason: string) => reasons[reason] ?? title(reason.toLowerCase());
export const stateLabel = (state: CaseState) => states[state];
const factName = (field: string) => names[field] ?? title(field);

export function sourceLabel(source: string) {
  return source === "voice" ? "Bolna voice" : source === "synthetic" ? "Synthetic" : "Manual";
}

function factValue(fact: Fact) {
  const value = fact.value;
  if (value === null || value === "UNKNOWN") return "Unknown";
  if (value === "NOT_COLLECTED") return "Waiting for pickup";
  if (value === "COLLECTED") return "Collected";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") return `${value} min`;
  if (Array.isArray(value)) return value.map(title).join(", ") || "None";
  return value;
}

function TimelineScale({ data }: { data: Case }) {
  const visible = data.deadline_minute !== null || data.full_eta !== null || data.partial_eta !== null;
  if (!visible) {
    return <p className="scale-empty"><Clock3 size={17} /> The timeline appears as deadline and partner reports arrive.</p>;
  }
  const points = [data.demo_minute, data.deadline_minute, data.full_eta_minute, data.partial_eta_minute]
    .filter((minute): minute is number => minute !== null);
  const start = Math.min(...points) - 3;
  const end = Math.max(...points, start + 16) + 3;
  const position = (value: number) => `${(value - start) / (end - start) * 100}%`;
  const screenReader = [
    `Demo time ${data.demo_time}`, data.cutoff && `safety cutoff ${data.cutoff}`,
    data.deadline && `deadline ${data.deadline}`, data.partial_eta && `without starter ${data.partial_eta}`,
    data.full_eta && `full order ${data.full_eta}`,
  ].filter(Boolean).join(", ");
  return <div className="scale" role="img" aria-label={screenReader}>
    <div className="scale-line">
      {data.cutoff_minute !== null && data.deadline_minute !== null && <span className="scale-margin"
        style={{ left: position(data.cutoff_minute), right: `calc(100% - ${position(data.deadline_minute)})` }} />}
      {data.cutoff_minute !== null && <span className="scale-point cutoff" style={{ left: position(data.cutoff_minute) }} />}
      {data.deadline_minute !== null && <span className="scale-point deadline" style={{ left: position(data.deadline_minute) }} />}
      <span className="scale-point now" style={{ left: position(data.demo_minute) }} />
      {data.partial_eta_minute !== null && <span className="scale-point partial" style={{ left: position(data.partial_eta_minute) }} />}
      {data.full_eta_minute !== null && <span className="scale-point full" style={{ left: position(data.full_eta_minute) }} />}
    </div>
    <div className="scale-key" aria-hidden="true">
      <span><i className="dot now" /> Now {data.demo_time}</span>
      {data.partial_eta && <span><i className="dot partial" /> Without starter {data.partial_eta}</span>}
      {data.full_eta && <span><i className="dot full" /> Full order {data.full_eta}</span>}
      {data.cutoff && <span><i className="dot cutoff" /> 2 min margin from {data.cutoff}</span>}
      {data.deadline && <span><i className="dot deadline" /> Deadline {data.deadline}</span>}
    </div>
  </div>;
}

function OfferHistory({ offers }: { offers: Offer[] }) {
  if (!offers.length) return null;
  return <section className="card offers" aria-label="Offer history">
    <div className="panel-heading"><History size={18} /><h2>Offer history</h2></div>
    {offers.slice().reverse().map((offer) => {
      const retired = offer.reason !== null && offer.reason !== "COMMITTED";
      return <div className={`offer-row ${retired ? "retired" : ""}`} key={offer.offer_number}>
        <div><strong className="offer-name">Offer {offer.offer_number}</strong>
          <p>{offer.options.map((option) => `${option.label} · ${option.refund_label}`).join(" / ")}</p></div>
        <span className={`pill ${retired ? "warning" : "green"}`}>
          {offer.reason ? reasonLabel(offer.reason) : `${offer.remaining_seconds}s real time left`}
        </span>
      </div>;
    })}
  </section>;
}

function EventText({ event }: { event: TimelineEvent }) {
  const details = event.details;
  const events: Record<string, string> = {
    run_started: "Order 104 opened", clock_advanced: "Demo clock advanced",
    fact_updated: `${factName(details.field ?? "fact")} updated`,
    offer_issued: `Offer ${details.number} created`, offer_readback: `Offer ${details.number} read back`,
    offer_retired: `Offer ${details.number} superseded`, checking: `Checking Offer ${details.number}`,
    approval_rejected: details.outcome === "AMOUNT_MISMATCH" ? "Approval blocked" : "Old approval rejected",
    confirmation_committed: "Confirmation committed",
    receipt: "Simulated receipt issued", review_queued: "Human review queued",
    pickup_clarification: "Pickup recheck requested", interrupted: "Customer interrupted",
    late_review_note: "Late update recorded for review", packing_delay: "Packing delayed 10 min",
    platform_flag: "Platform delay flag updated",
  };
  return <>{events[event.kind] ?? title(event.kind)}</>;
}

export function Evidence({ data, activeRole }: { data: Case; activeRole?: Role }) {
  return <section className="evidence" aria-labelledby="evidence-title">
    <div className="section-title"><h2 id="evidence-title">Case evidence</h2><span>Source and demo time</span></div>
    <div className="evidence-grid">
      {roles.map((role) => {
        const Icon = roleIcons[role];
        const facts = data.facts.filter((fact) => fact.role === role);
        return <article className={`card evidence-card ${role}`} key={role}>
          <header><div className="role-icon"><Icon size={18} /></div><h3>{roleLabels[role]}</h3>
            {activeRole === role && <span className="pill green">Live voice</span>}
            {data.clarification?.role === role && <span className="pill warning">Recheck</span>}
          </header>
          {facts.length ? <dl>{facts.map((fact) => <div className="fact" key={fact.id}>
            <dt>{factName(fact.field)}</dt><dd>{factValue(fact)}</dd>
            <small>{sourceLabel(fact.source)} · {fact.time}{fact.stale ? " · Stale" : ""}</small>
          </div>)}</dl> : <p className="empty-note">No {roleLabels[role].toLowerCase()} report yet.</p>}
        </article>;
      })}
    </div>
  </section>;
}

export function Events({ data }: { data: Case }) {
  const events = data.timeline.filter((event) => event.kind !== "fact_updated" || event.details.field !== "deadline_confirmed");
  return <section className="card activity">
    <div className="panel-heading"><History size={18} /><h2>Case activity</h2><span className="panel-aside">Newest first</span></div>
    <ol>{events.map((event) => <li key={event.id}>
      <time>{event.time}</time><span className={`event-dot ${event.role}`} aria-hidden="true" />
      <strong><EventText event={event} /></strong><span className="event-source">{sourceLabel(event.source)}</span>
    </li>)}</ol>
  </section>;
}

function Summary({ data }: { data: Case }) {
  if (data.receipt) {
    const receipt = data.receipt;
    return <section className="card receipt" aria-label="Simulated receipt">
      <div className="panel-heading"><ReceiptText size={21} /><h2>Resolution receipt</h2><span className="pill green">Simulated</span></div>
      <div className="receipt-body">
        <div><span>Refund</span><strong>{receipt.refund_label}</strong></div>
        <div><span>Retained</span><strong>{receipt.retained_label}</strong></div>
        <div><span>Original payment</span><strong>{receipt.original_label}</strong></div>
      </div>
      <dl className="receipt-details">
        <div><dt>Decision</dt><dd>{receipt.label}</dd></div><div><dt>Arrival</dt><dd>{receipt.eta_label ?? "No delivery"}</dd></div>
        <div><dt>Kept</dt><dd>{receipt.kept.map(title).join(", ") || "None"}</dd></div>
        <div><dt>Removed</dt><dd>{receipt.removed.map(title).join(", ") || "None"}</dd></div>
        <div><dt>Receipt</dt><dd>{receipt.receipt_id}</dd></div><div><dt>Quote</dt><dd>Offer {receipt.offer_number}</dd></div>
      </dl>
      <details><summary>Offer identifier</summary><code className="identifier">{receipt.offer_id}</code></details>
    </section>;
  }
  if (data.review) {
    const summary = data.review.summary;
    return <section className="card review">
      <div className="panel-heading"><CircleAlert size={20} /><h2>Queued for human review</h2><span className="pill warning">{data.review.id}</span></div>
      <p>{reasonLabel(data.review.reason)}. Automated decisions are paused.</p>
      <details><summary>Review summary</summary>
        <p>{summary.order_id} · Deadline {summary.deadline ?? "pending"} · {summary.offers.length} recorded offers</p>
        {summary.unresolved_question && <p>{summary.unresolved_question.question}</p>}
        <ul>{summary.facts.map((fact) => <li key={fact.id}>{roleLabels[fact.role]} · {factName(fact.field)} · {factValue(fact)} · {sourceLabel(fact.source)} · {fact.time}</li>)}</ul>
      </details>
    </section>;
  }
  if (data.clarification) {
    return <section className="card review"><div className="panel-heading"><CircleAlert size={20} />
      <h2>Waiting for pickup clarification</h2></div><p>Ask {roleLabels[data.clarification.role].toLowerCase()} once. {data.clarification.question}</p></section>;
  }
  return null;
}

export function Decision({ data }: { data: Case }) {
  const lastRetired = data.offers.findLast((offer) => offer.reason === "ETA_CROSSED_CUTOFF");
  const wasRejected = lastRetired && data.timeline.some((event) =>
    event.kind === "approval_rejected" && event.details.number === lastRetired.offer_number);
  const revised = lastRetired && lastRetired.partial_eta !== data.partial_eta && !data.receipt && !data.review;
  let heading = "Can it arrive in time?";
  let description = "Confirm the customer deadline and gather kitchen and rider estimates.";
  if (data.deadline) heading = `Can it arrive by ${data.deadline}?`;
  if (data.full_eta && data.deadline_confirmed) {
    description = data.full_on_time ? "The full order fits the arrival window."
      : data.candidates.some((candidate) => candidate.choice === "OMIT_STARTER" && candidate.eligible)
        ? "Biryani and lime soda can arrive within the window if the customer removes the starter."
        : "The current delivery estimates miss the required arrival window.";
  }
  if (data.state === "RESOLVED") {
    heading = "Order resolved.";
    description = "The case has one recorded decision.";
  } else if (data.state === "REVIEW" || data.state === "CLARIFICATION") {
    description = "Settlement is paused while the case is checked.";
  }
  return <>
    <Summary data={data} />
    <section className="card decision" aria-labelledby="decision-title">
      <div className="decision-meta"><PackageCheck size={18} /><strong>Delivery decision</strong>
        <span className="pill neutral">{data.pickup === "NOT_COLLECTED" ? "Awaiting pickup" : title(data.pickup.toLowerCase())}</span>
      </div>
      <h1 id="decision-title">{heading}</h1>
      <p className="decision-intro">{description}</p>
      {revised && <div className="change-callout" role="status">
        <CircleAlert size={21} /><div>
          <strong>Waiting for a new decision</strong>
          <p><s>Offer {lastRetired.offer_number}</s> · <s>{lastRetired.partial_eta}</s> <ArrowRight size={14} /> {data.partial_eta ?? "ETA unknown"}</p>
          {wasRejected && <p className="reject-note">Old approval rejected · {data.refund_count} refund postings</p>}
        </div>
      </div>}
      <div className="compare" aria-label="Delivery and cancellation options">
        {data.candidates.map((candidate) => {
          const cancel = candidate.choice === "CANCEL_ALL";
          const result = cancel ? "No delivery" : candidate.eta_label ?? "ETA pending";
          return <article className={`option ${candidate.eligible ? "eligible" : "excluded"}`} key={candidate.choice}>
            <span className="option-name">{candidate.label}</span>
            <strong>{result}</strong>
            <span className="option-refund">{candidate.refund_label} simulated refund</span>
            <small>{candidate.eligible ? <><Check size={13} /> Eligible</> : candidate.reason ?? "Unavailable now"}</small>
          </article>;
        })}
      </div>
      <TimelineScale data={data} />
    </section>
    <OfferHistory offers={data.offers} />
  </>;
}

export function OrderTicket({ data }: { data: Case }) {
  return <section className="card ticket">
    <div className="panel-heading"><ReceiptText size={18} /><h2>Order ticket</h2><span className="pill neutral">Prepaid</span></div>
    <ul>{data.items.map((item) => <li key={item.id}>
      <span className={data.current_items.includes(item.id) ? "" : "removed-item"}>{title(item.name)}</span>
      <strong>{item.price}</strong>
    </li>)}</ul>
    <div className="ticket-total"><span>Original payment</span><strong>{data.original_label}</strong></div>
    <div className="ticket-foot"><ArrowDownToLine size={15} /> {data.refund_count} simulated refund {data.refund_count === 1 ? "posting" : "postings"}</div>
  </section>;
}
