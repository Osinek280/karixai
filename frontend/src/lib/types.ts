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
