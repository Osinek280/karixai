export type Status = {
  worker: boolean;
  failed: { id: number; kind: string; error: string; finished: string }[];
};

export type KeyState = {
  hint: string;
  problem: string | null;
  checked: string;
} | null;

export type MailAccount = {
  kind: "gmail" | "custom";
  sender: string;
  email: string;
  login: string;
  smtp_host: string;
  smtp_port: number;
  smtp_security: "ssl" | "starttls";
  imap_host: string;
  imap_port: number;
  imap_security: "ssl" | "starttls";
  problem: string | null;
  checked: string;
};

export type Settings = {
  footer: string;
  notify_email: string;
  ai_limit: number | null;
  ai_spent: number;
  ai_model: string;
  mail: MailAccount | null;
  openai: KeyState;
  youtube: KeyState;
};

export type CriterionKind =
  "topic" | "content" | "language" | "activity" | "subscribers" | "other";

export type Criterion = {
  kind: CriterionKind;
  required: boolean;
  text: string;
  languages: string[];
  days: number | null;
  minimum: number | null;
  maximum: number | null;
};

export type Offer = { id: number | null; name: string; body: string };

export type Product = {
  id: number;
  name: string;
  platform: string;
  description: string;
  url: string;
  trailer: string;
  subject: string;
  criteria: Criterion[];
  offers: Offer[];
  missing: string[];
  tag: string;
};

export type Search = {
  id: number;
  product_id: number;
  product: string;
  name: string;
  wanted: number;
  by_videos: boolean;
  by_channels: boolean;
  state: "running" | "paused" | "done" | "stopped";
  note: string | null;
  created: string;
  found: number;
  checked: number;
  known: number;
  waiting: number;
  matched: number;
  queries?: {
    phrase: string;
    source: "video" | "channel";
    pages: number;
    found: number;
  }[];
};

export type Verdict = "match" | "review" | "no_match" | "waiting";

export type Result = {
  kind: CriterionKind;
  label: string;
  required: boolean;
  status: "met" | "not_met" | "unknown" | "skipped";
  reason: string;
  quote: string;
};

export type Contact = {
  id: number;
  email: string;
  business: boolean;
  certain: boolean;
  reason: string;
  source: string;
  accepted: boolean | null;
  usable: boolean;
};

export type Evaluation = {
  id: number;
  product_id: number;
  product: string;
  creator_id: number;
  name: string;
  handle: string;
  avatar: string;
  url: string;
  subscribers: number | null;
  latest: string | null;
  gone: boolean;
  verdict: Verdict;
  decision: "match" | "no_match" | null;
  status: Verdict;
  contact: "certain" | "doubtful" | "none";
  results: Result[];
  summary: string;
  contacts: Contact[];
};

export type Mode = "test" | "trial" | "live";

export type Sending = {
  mode: Mode;
  paused: boolean;
  pause_reason: string | null;
  daily_limit: number;
  trial_emails: string[];
  problem: string | null;
  next: string | null;
  test_inbox: string;
  queued: number;
  sent: number;
  uncertain: number;
};

export type ConversationStatus = "decision" | "queued" | "waiting" | "closed";

export type Outcome =
  | "accepted"
  | "no_reply"
  | "offers_exhausted"
  | "opted_out"
  | "bounced"
  | "taken_over"
  | "ended";

export type Conversation = {
  id: number;
  product_id: number;
  product: string;
  creator_id: number;
  channel: string;
  url: string | null;
  email: string;
  mode: Mode;
  subject: string;
  status: ConversationStatus;
  need: string | null;
  outcome: Outcome | null;
  changed: string;
  last_direction: "in" | "out" | null;
  last_at: string | null;
};

export type Message = {
  id: number;
  direction: "in" | "out";
  kind:
    "offer" | "reminder" | "answer" | "manual" | "reply" | "auto" | "bounce";
  state:
    | "draft"
    | "queued"
    | "sending"
    | "sent"
    | "uncertain"
    | "failed"
    | "received";
  offer_id: number | null;
  offer: string | null;
  subject: string;
  body: string;
  footer: string;
  from_email: string;
  due: string | null;
  at: string | null;
  error: string | null;
  intent: Intent | null;
  /** Why it is not certain that this mail belongs to the conversation. */
  doubt: string | null;
  summary: string;
  warning: string;
};

export type ConversationDetails = Conversation & { messages: Message[] };

export type Intent =
  "accept" | "decline" | "question" | "own_price" | "opt_out" | "unclear";

export type ReplyNotice = {
  id: number;
  conversation_id: number;
  title: string;
  seen: string | null;
  mail: "none" | "waiting" | "sending" | "sent" | "failed";
  error: string | null;
};

export type Inbox = {
  mailbox: {
    email: string;
    checked: string | null;
    problem: string | null;
    folders: string[];
  } | null;
  strays: {
    id: number;
    from_email: string;
    from_name: string;
    subject: string;
    body: string;
    at: string;
    candidates: { id: number; creator: string; product: string }[];
  }[];
};
