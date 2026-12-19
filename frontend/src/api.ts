export const roles = ["customer", "restaurant", "rider"] as const;
export type Role = (typeof roles)[number];
export type Choice = "KEEP_FULL" | "OMIT_STARTER" | "CANCEL_ALL";
export type Tool = "save_fact" | "get_options" | "confirm_choice" | "request_human";
export type CaseState = "GATHERING" | "OFFERED" | "AWAITING_CONFIRMATION" | "CHECKING" |
  "CLARIFICATION" | "REVIEW" | "RESOLVED";
export type Item = "biryani" | "lime_soda" | "starter";

export interface Option {
  choice: Choice;
  label: string;
  kept: Item[];
  removed: Item[];
  eta: number | null;
  eta_label: string | null;
  refund_paise: number;
  retained_paise: number;
  refund_label: string;
  retained_label: string;
  readback: string;
}

export interface Receipt extends Option {
  receipt_id: string;
  order_id: string;
  original_label: string;
  offer_id: string;
  offer_number: number;
  recorded_at: string;
  simulated: boolean;
}

export interface Fact {
  id: number;
  role: Role;
  field: string;
  source: string;
  value: string | boolean | number | string[] | null;
  time: string;
  stale: boolean;
}

export interface Offer {
  offer_number: number;
  expires_at: string;
  options: Option[];
  reason: string | null;
  remaining_seconds: number;
  partial_eta: string | null;
  full_eta: string | null;
}

export interface TimelineEvent {
  id: number;
  role: Role | "operator";
  source: string;
  time: string;
  real_at: string;
  kind: string;
  details: { reason?: string; outcome?: string; number?: number; field?: string; receipt_id?: string };
}

interface Clarification {
  role: Role;
  question: string;
}

export interface Case {
  run_id: string;
  revision: number;
  state: CaseState;
  order_id: string;
  demo_minute: number;
  demo_time: string;
  deadline: string | null;
  deadline_local: string | null;
  deadline_minute: number | null;
  deadline_confirmed: boolean;
  cutoff: string | null;
  cutoff_minute: number | null;
  full_eta: string | null;
  full_eta_minute: number | null;
  full_on_time: boolean;
  partial_eta: string | null;
  partial_eta_minute: number | null;
  partial_on_time: boolean;
  partners_seeded: boolean;
  platform_delayed: boolean;
  pickup: string;
  original_label: string;
  items: { id: Item; name: string; price: string }[];
  current_items: Item[];
  candidates: (Option & { eligible: boolean; reason?: string })[];
  timeline: TimelineEvent[];
  facts: Fact[];
  offers: Offer[];
  missing_fields: string[];
  reason: string;
  receipt: Receipt | null;
  refund_count: number;
  clarification: Clarification | null;
  review: { id: string; reason: string; summary: {
    order_id: string; deadline: string | null; facts: Fact[]; offers: Offer[];
    unresolved_question: Clarification | null;
  } } | null;
}

export type ToolStatus =
  "SAVED" | "NEEDS_READBACK" | "NEEDS_CLARIFICATION" | "BOOTSTRAP" | "INTERRUPTED" |
  "SAFETY_STOP" | "CLARIFICATION" | "REVIEW_QUEUED" | "RESOLVED" | "NO_RECEIPT" |
  "INFORMATIONAL" | "GATHERING" | "AWAITING_CONFIRMATION" | "CHOICE_UNAVAILABLE" |
  "REQUOTE_REQUIRED" | "DECISION_REQUIRED" | "OFFER_NOT_LAST_SPOKEN" | "READBACK_REQUIRED" |
  "AMBIGUOUS" | "CHOICE_NOT_PRESENTED";

interface ReplyFields {
  spoken_text: string;
  offer_id?: string;
  old_offer_id?: string;
  new_offer_id?: string;
  offer_number?: number;
  expires_at?: string;
  options?: Option[];
  receipt?: Receipt;
  deadline_local?: string;
  review_id?: string;
  missing_fields?: string[];
  reason_codes?: string[];
  instruction?: string;
}

export type ToolReply = ReplyFields & (
  | { status: "AWAITING_CONFIRMATION"; offer_id: string; offer_number: number; options: Option[] }
  | { status: "REQUOTE_REQUIRED"; old_offer_id: string; needs_fresh_confirmation: true }
  | { status: "RESOLVED"; receipt: Receipt }
  | { status: "RESOLVED"; instruction: string }
  | { status: Exclude<ToolStatus, "AWAITING_CONFIRMATION" | "REQUOTE_REQUIRED" | "RESOLVED"> }
);

export interface Operator {
  unlocked: boolean;
  token_required: boolean;
  voice: Record<Role, boolean>;
}

export class ApiError extends Error {
  constructor(public status: number, public reason: string, message: string) {
    super(message);
  }
}

export async function request<T>(path: string, body?: object, signal?: AbortSignal): Promise<T> {
  const timeout = AbortSignal.timeout(13_000);
  let response: Response;
  try {
    response = await fetch(path, {
      method: body ? "POST" : "GET",
      ...(body && { body: JSON.stringify(body), headers: { "Content-Type": "application/json" } }),
      signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
      cache: "no-store",
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new ApiError(0, "DISCONNECTED", "Connection lost. Verification is unavailable.");
  }
  const result = await response.json().catch(() => null);
  if (!response.ok || result === null) {
    throw new ApiError(response.status, result?.reason ?? "UNAVAILABLE",
      result?.spoken_text ?? "Verification is unavailable.");
  }
  return result as T;
}
