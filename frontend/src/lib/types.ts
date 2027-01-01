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
