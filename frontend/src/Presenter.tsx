import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import {
  AudioLines, ChevronDown, Clock3, LockKeyhole, Mic, Play, RotateCcw, SlidersHorizontal, Square, TimerReset,
} from "lucide-react";
import { ApiError, request, roles } from "./api";
import type { Case, Choice, Operator, Role, Tool, ToolReply } from "./api";
import { roleIcons, roleLabels, title } from "./Board";
import { useVoice } from "./useVoice";

type Refresh = () => Promise<Case | undefined>;
type DemoAction = "reset" | "advance" | "seed-partners" | "delay" | "inject" | "purge";
type Command = Record<string, string | boolean | number | null>;
type Submit = (tool: Tool, command: Command, role?: Role) => void;
type Voice = ReturnType<typeof useVoice>;

interface Props {
  data: Case;
  offline: boolean;
  refresh: Refresh;
  voice: Voice;
}

const fieldOptions = {
  customer: ["deadline_in_minutes", "deadline_local", "verify_deadline", "must_have", "allow_omit", "no_substitution", "interrupt"],
  restaurant: ["full_wait", "partial_wait", "removable", "packed", "pickup", "unreachable"],
  rider: ["safe", "arrival_wait", "travel_minutes", "pickup"],
};

const fieldLabels: Record<string, string> = {
  deadline_in_minutes: "Deadline in minutes", deadline_local: "Absolute deadline", verify_deadline: "Verify read-back time",
  must_have: "Required items", allow_omit: "Allowed omissions", no_substitution: "No substitutions",
  interrupt: "Interrupt readback", full_wait: "Full basket ready in (minutes)",
  partial_wait: "Basket without starter ready in (minutes)", removable: "Can remove starter",
  packed: "Packed items", pickup: "Pickup status", unreachable: "Kitchen unavailable",
  safe: "Safely stopped", arrival_wait: "At restaurant in (minutes)", travel_minutes: "Travel after pickup (minutes)",
};

const defaultValues: Record<string, string> = {
  deadline_in_minutes: "15", deadline_local: "13:30", verify_deadline: "13:00", must_have: "biryani",
  allow_omit: "starter", no_substitution: "true", interrupt: "", full_wait: "20", partial_wait: "0",
  removable: "true", packed: "biryani,lime_soda", pickup: "NOT_COLLECTED", unreachable: "true",
  safe: "true", arrival_wait: "0", travel_minutes: "8",
};

function RoleForm({ role, submit, data }: { role: Role; submit: Submit; data: Case }) {
  const [field, setField] = useState(fieldOptions[role][0]);
  const [value, setValue] = useState(defaultValues[field]);
  const [correction, setCorrection] = useState(false);
  function change(next: string) {
    setField(next);
    setValue(next === "verify_deadline" && data.deadline_local ? data.deadline_local : defaultValues[next]);
  }
  const itemField = ["must_have", "allow_omit", "packed"].includes(field);
  const boolField = ["no_substitution", "removable", "safe", "unreachable"].includes(field);
  const timeField = ["deadline_local", "verify_deadline"].includes(field);
  return <form className="fact-form" onSubmit={(event) => {
    event.preventDefault();
    submit("save_fact", { field, value, correction }, role);
  }}>
    <label>Report field<select value={field} onChange={(event) => change(event.target.value)}>
      {fieldOptions[role].map((name) => <option key={name} value={name}>{fieldLabels[name]}</option>)}
    </select></label>
    {itemField ? <div className="item-checkboxes" role="group" aria-label="Report items">
      {data.items.map((item) => <label key={item.id}><input type="checkbox" checked={value.split(",").includes(item.id)}
        onChange={(event) => setValue(event.target.checked ? [...value.split(",").filter(Boolean), item.id].join(",")
          : value.split(",").filter((old) => old !== item.id).join(","))} /> {title(item.name)}</label>)}
    </div> : field === "interrupt" ? null : <label>Report value
      {field === "pickup" ? <select value={value} onChange={(event) => setValue(event.target.value)}>
        <option value="NOT_COLLECTED">Waiting for pickup</option><option value="COLLECTED">Collected</option>
        <option value="UNKNOWN">Unknown</option>
      </select> : boolField ? <select value={value} onChange={(event) => setValue(event.target.value)}>
        <option value="true">Yes</option><option value="false">No</option>
      </select> : <input type={timeField ? "time" : "number"} value={value}
        {...(!timeField && { min: 0, max: 180 })} required onChange={(event) => setValue(event.target.value)} />}
    </label>}
    <label className="checkbox"><input type="checkbox" checked={correction} onChange={(event) => setCorrection(event.target.checked)} /> This corrects a previous report</label>
    <button className="button outline" type="submit">Save manual report</button>
  </form>;
}

function loadOffer(run: string): ToolReply | undefined {
  try {
    const value = sessionStorage.getItem(`bol_offer_${run}`);
    return value ? JSON.parse(value) as ToolReply : undefined;
  } catch {
    return undefined;
  }
}

export function Presenter({ data, offline, refresh, voice }: Props) {
  const [operator, setOperator] = useState<Operator>();
  const [token, setToken] = useState("");
  const [role, setRole] = useState<Role>("customer");
  const [language, setLanguage] = useState<"en" | "hi">("en");
  const [busy, setBusy] = useState(false);
  const [answer, setAnswer] = useState<ToolReply>();
  const [offer, setOffer] = useState<ToolReply | undefined>(() => loadOffer(data.run_id));
  const [error, setError] = useState("");
  const [reviewReason, setReviewReason] = useState("CUSTOMER_REQUEST");
  const sessions = useRef<Partial<Record<Role, string>>>({});
  const replay = useRef<{ session: string; tool: Tool; command: Command } | null>(null);
  const gate = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    void request<Operator>("/api/operator", undefined, controller.signal).then(setOperator).catch(() => undefined);
    return () => controller.abort();
  }, []);

  function updateReply(result: ToolReply) {
    setAnswer(result);
    if ((result.status === "AWAITING_CONFIRMATION" || result.status === "REQUOTE_REQUIRED") && result.offer_id) {
      setOffer(result);
      try { sessionStorage.setItem(`bol_offer_${data.run_id}`, JSON.stringify(result)); } catch { /* optional browser storage */ }
    }
  }

  async function act(task: () => Promise<void>) {
    if (gate.current || offline) return;
    gate.current = true;
    setBusy(true);
    setError("");
    try {
      await task();
      await refresh();
    } catch (error) {
      setError(error instanceof Error ? error.message : "Could not verify the operation.");
      if (error instanceof ApiError && error.reason === "OPERATOR_REQUIRED") {
        setOperator((old) => old && { ...old, unlocked: false });
      }
      await refresh();
    } finally {
      gate.current = false;
      setBusy(false);
    }
  }

  async function runTool(tool: Tool, command: Command, target = role) {
    let session = sessions.current[target];
    if (!session) {
      session = (await request<{ session: string }>("/api/manual/session", { role: target })).session;
      sessions.current[target] = session;
    }
    const payload = { session, tool, command: { event_id: crypto.randomUUID(), ...command } };
    if (tool === "confirm_choice") replay.current = payload;
    try {
      updateReply(await request<ToolReply>("/api/manual", payload));
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      if (error.reason === "SESSION_CLOSED") delete sessions.current[target];
      if (error.status !== 0 && error.status < 500) throw error;
      const latest = await refresh();
      if (tool === "confirm_choice" && latest?.run_id === data.run_id && latest.receipt) {
        updateReply({ status: "RESOLVED", spoken_text: "The original simulated receipt was recovered.", receipt: latest.receipt });
        return;
      }
      if (latest?.run_id !== data.run_id) throw error;
      updateReply(await request<ToolReply>("/api/manual", payload));
    }
  }

  const submit: Submit = (tool, command, target) => { void act(() => runTool(tool, command, target)); };

  function demo(action: DemoAction, args: Command = {}) {
    if (action === "purge" && !window.confirm("Delete all local demo runs and receipts?")) return;
    if (action === "reset" || action === "purge") voice.stop();
    void act(async () => {
      await request(`/api/demo/${action}`, { event_id: crypto.randomUUID(), run_id: data.run_id, action, ...args });
      if (action === "reset" || action === "purge") {
        sessionStorage.removeItem(`bol_offer_${data.run_id}`);
      }
    });
  }

  function unlock(event: FormEvent) {
    event.preventDefault();
    void act(async () => {
      if (operator?.token_required) await request("/api/operator/login", { token });
      else await request("/api/operator/local", {});
      setOperator(await request<Operator>("/api/operator"));
      setToken("");
    });
  }

  function guidedBrief() {
    void act(async () => {
      await runTool("save_fact", { field: "must_have", value: "biryani" }, "customer");
      await runTool("save_fact", { field: "allow_omit", value: "starter" }, "customer");
      await runTool("save_fact", { field: "deadline_in_minutes", value: "15" }, "customer");
    });
  }

  const unavailable = offline || busy;
  const closed = data.state === "RESOLVED" || data.state === "REVIEW";
  const voiceBusy = ["minting", "permission", "connecting", "active"].includes(voice.voice.state);
  const voiceState = {
    idle: "Ready for a call", minting: "Creating a Bolna session", permission: "Waiting for microphone access",
    connecting: "Connecting to Bolna", active: "Live voice", ended: "Call ended", error: "Voice unavailable",
  }[voice.voice.state];
  const confirmChoice = (choice: Choice) => {
    if (offer?.offer_id) submit("confirm_choice", { offer_id: offer.offer_id, choice, intent: "explicit_choice" }, "customer");
  };
  return <section className="card presenter" id="presenter" aria-labelledby="presenter-title">
    <div className="panel-heading"><SlidersHorizontal size={18} /><h2 id="presenter-title">Presenter controls</h2>
      {operator?.unlocked && <button type="button" className="icon-button panel-aside" aria-label="Lock presenter controls" title="Lock presenter controls"
        onClick={() => void act(async () => {
          voice.stop();
          await request("/api/operator/lock", {});
          setOperator((old) => old && { ...old, unlocked: false });
        })}><LockKeyhole size={16} /></button>}
    </div>
    {!operator?.unlocked ? <form className="unlock" onSubmit={unlock}>
      <p>Unlock to run the guided simulation or start a role session.</p>
      {operator?.token_required && <label>Presenter token<input type="password" autoComplete="off"
        minLength={20} required value={token} onChange={(event) => setToken(event.target.value)} /></label>}
      <button className="button primary" disabled={unavailable || !operator}><LockKeyhole size={16} /> Unlock presenter</button>
    </form> : <>
      <div className="presenter-meta"><span className="pill neutral">Manual simulation</span><button className="button text"
        disabled={unavailable} onClick={() => demo("reset")}><RotateCcw size={15} /> Reset demo</button></div>
      <fieldset disabled={unavailable} className="guided">
        <legend>Guided demo</legend>
        <button className={`button ${!data.deadline ? "primary" : "outline"}`} disabled={closed || !!data.deadline}
          onClick={guidedBrief}><Play size={16} /> Load customer brief</button>
        {!data.deadline_confirmed && <button className={`button ${data.deadline ? "primary" : "outline"}`}
          disabled={!data.deadline_local || closed} onClick={() => submit("save_fact",
            { field: "verify_deadline", value: data.deadline_local }, "customer")}>Confirm {data.deadline ?? "the"} deadline</button>}
        <button className={`button ${data.deadline_confirmed && !data.partners_seeded ? "primary" : "outline"}`}
          disabled={closed || data.partners_seeded} onClick={() => demo("seed-partners")}>
          <Clock3 size={16} /> {data.partners_seeded ? "Partner reports loaded" : "Load partner facts · 12:46"}
        </button>
        <button className={`button ${data.partners_seeded && !offer ? "primary" : "outline"}`} disabled={closed}
          onClick={() => submit("get_options", { mode: "present" }, "customer")}><AudioLines size={16} /> Read back options</button>
        <div className="button-pair">
          <button className="button alert" disabled={closed || (!data.facts.some((fact) => fact.field === "partial_wait"))}
            onClick={() => demo("delay")}><TimerReset size={16} /> Add 10 min</button>
          <button className="button outline compact" disabled={closed} onClick={() => demo("advance", { minutes: 1 })}>+1 min</button>
          <button className="button outline compact" disabled={closed} onClick={() => demo("advance", { minutes: 5 })}>+5 min</button>
        </div>
        {offer?.options?.length && !closed ? <div className="decision-actions">
          <p>Reply to Offer {offer.offer_number}</p>
          {offer.options.map((option) => <button className="button primary" key={option.choice} onClick={() => confirmChoice(option.choice)}>
            {option.label}
          </button>)}
          <button className="button outline" onClick={() => submit("confirm_choice",
            { offer_id: offer.offer_id ?? "", intent: "contextual_yes" }, "customer")}>Say yes</button>
        </div> : null}
      </fieldset>
      <details className="operator-details">
        <summary>Role sessions and edge cases <ChevronDown size={16} /></summary>
        <fieldset disabled={unavailable}>
          <legend className="sr-only">Role controls</legend>
          {data.demo_minute === 0 && !closed && <button className="button outline voice-advance" onClick={() => demo("advance")}>
            Advance to 12:46 without partner facts
          </button>}
          <div className="role-tabs" role="group" aria-label="Role">
            {roles.map((tab) => {
              const Icon = roleIcons[tab];
              return <button className={tab} key={tab} aria-pressed={tab === role} onClick={() => {
                if (tab !== role) voice.stop();
                setRole(tab);
              }}><Icon size={15} /> {roleLabels[tab]}</button>;
            })}
          </div>
          <div className="voice-controls">
            {role === "customer" && <label>Voice language<select value={language}
              onChange={(event) => setLanguage(event.target.value as "en" | "hi")}>
              <option value="en">English</option><option value="hi">Hindi</option>
            </select></label>}
            <button className="button outline" disabled={!operator.voice[role] || voiceBusy}
              onClick={() => voice.start(role, role === "customer" ? language : "en")}>
              <Mic size={16} /> Speak as {roleLabels[role].toLowerCase()}
            </button>
            {voiceBusy && <button className="button outline" onClick={() => voice.stop()}><Square size={14} /> End call</button>}
            <p role="status">{voice.voice.message || (operator.voice[role] ? voiceState : "Live voice requires Bolna setup.")}</p>
          </div>
          <div className="stack">
            <button className="button outline" onClick={() => submit("save_fact", { field: "bootstrap", value: "" })}>Resume this role</button>
            <button className="button outline" onClick={() => void act(async () => {
              sessions.current[role] = (await request<{ session: string }>("/api/manual/session", { role, fresh: true })).session;
              if (role === "customer") {
                setOffer(undefined);
                replay.current = null;
                sessionStorage.removeItem(`bol_offer_${data.run_id}`);
              }
              await runTool("save_fact", { field: "bootstrap", value: "" });
            })}>Start fresh manual session</button>
          </div>
          <RoleForm key={role} role={role} submit={submit} data={data} />
          {role === "customer" && <div className="stack edge-controls">
            <button className="button outline" onClick={() => submit("get_options", { mode: "informational" })}>What would cancellation cost?</button>
            <button className="button outline" onClick={() => submit("get_options", { mode: "immediate_cancel" })}>Just cancel it</button>
            <button className="button outline" onClick={() => submit("get_options", { mode: "receipt" })}>Check receipt</button>
            <button className="button outline" disabled={!replay.current} onClick={() => void act(async () => {
              if (replay.current) updateReply(await request<ToolReply>("/api/manual", replay.current));
            })}>Replay last approval</button>
          </div>}
          <form className="fact-form edge-controls" onSubmit={(event) => {
            event.preventDefault();
            submit("request_human", { reason: reviewReason });
          }}>
            <label>Review reason<select value={reviewReason} onChange={(event) => setReviewReason(event.target.value)}>
              <option value="CUSTOMER_REQUEST">Wants a person</option><option value="PICKUP_UNRESOLVED">Pickup unavailable</option>
              <option value="ALLERGY">Ingredient or allergy question</option><option value="EMERGENCY">Urgent safety concern</option>
              <option value="NOT_UNDERSTOOD">Repeated ambiguity</option><option value="UNSUPPORTED">Unsupported request</option>
              <option value="BACKEND_FAILURE">Verification failed</option><option value="REPEATED_ABUSE">Repeated abuse</option>
            </select></label>
            <button className="button outline">Request human review</button>
          </form>
          <div className="stack edge-controls">
            <button className="button outline" disabled={closed} onClick={() => demo("inject", { kind: "collected" })}>Mark kitchen report collected</button>
            <button className="button outline" disabled={closed} onClick={() => demo("inject", { kind: "conflict" })}>Inject conflicting pickup reports</button>
            <button className="button outline" disabled={closed} onClick={() => demo("inject", { kind: "unreachable" })}>Kitchen no answer</button>
            <button className="button outline" disabled={closed}
              onClick={() => demo("inject", { kind: data.platform_delayed ? "platform-not-delayed" : "platform-delayed" })}>
              Platform delayed · {data.platform_delayed ? "Yes" : "No"}
            </button>
            <button className="button text" onClick={() => demo("purge")}>Purge local test records</button>
          </div>
        </fieldset>
      </details>
    </>}
    {offline && <p className="alert-box" role="alert">Handoff pending. Record the review offline with the presenter and retry after reconnecting.</p>}
    {error && <p className="alert-box" role="alert">{error}</p>}
    {answer && <div className="reply" role="status"><span>Manual tool reply</span><p>{answer.spoken_text}</p></div>}
  </section>;
}
