import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent, type ReactNode } from "react";
import { toast } from "sonner";
import { BlockedCard, SendingCard } from "@/components/Sending";
import { Button } from "@/components/ui/button";
import { Confirm } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import {
  Badge,
  Card,
  CardTitle,
  Loading,
  Notice,
  Page,
} from "@/components/ui/layout";
import { api, type ApiError } from "@/lib/api";
import type { KeyState, MailAccount, Settings } from "@/lib/types";
import { formatDateTime } from "@/lib/utils";

export function useSettings() {
  return useQuery({
    queryKey: ["settings"],
    queryFn: () => api.get<Settings>("/settings"),
  });
}

export function SettingsPage() {
  const settings = useSettings();
  return (
    <Page
      title="Ustawienia"
      hint="Skrzynka, stopka i klucze. Hasła i klucze są szyfrowane, a panel nigdy ich nie pokazuje."
    >
      {settings.isError && <Notice tone="bad">{settings.error.message}</Notice>}
      {settings.isPending && <Loading />}
      {settings.data && (
        <>
          <MailCard account={settings.data.mail} />
          <TextCard
            title="Stopka"
            hint="Dodawana na końcu każdej wiadomości."
            value={settings.data.footer}
            save={(footer) => api.put("/settings/footer", { footer })}
          />
          <SendingCard />
          <TextCard
            title="Powiadomienia"
            hint="Na ten adres przychodzi mail, gdy twórca się zgodzi albo potrzebna jest Twoja decyzja."
            value={settings.data.notify_email}
            single
            save={(email) => api.put("/settings/notify", { email })}
          />
          <div className="grid items-start gap-6 lg:grid-cols-2">
            <KeyCard
              name="openai"
              title="Klucz OpenAI"
              hint={`Model ${settings.data.ai_model} ocenia twórców i pisze szkice.`}
              state={settings.data.openai}
              help={
                <>
                  Klucz utworzysz na{" "}
                  <Link to="https://platform.openai.com/api-keys">
                    platform.openai.com
                  </Link>
                  . Konto musi mieć doładowane środki.
                </>
              }
            >
              <AiLimit settings={settings.data} />
            </KeyCard>
            <KeyCard
              name="youtube"
              title="Klucz YouTube"
              hint="Służy do wyszukiwania kanałów. Jest bezpłatny."
              state={settings.data.youtube}
              help={
                <>
                  W{" "}
                  <Link to="https://console.cloud.google.com/apis/library/youtube.googleapis.com">
                    Google Cloud
                  </Link>{" "}
                  włącz YouTube Data API v3, a potem w zakładce „Dane logowania”
                  utwórz klucz API.
                </>
              }
            />
          </div>
          <BlockedCard />
        </>
      )}
    </Page>
  );
}

function Link({ to, children }: { to: string; children: ReactNode }) {
  return (
    <a
      href={to}
      target="_blank"
      rel="noreferrer"
      className="text-primary underline underline-offset-2"
    >
      {children}
    </a>
  );
}

function State({ value }: { value: { problem: string | null } | null }) {
  if (!value) return <Badge>Brak</Badge>;
  return value.problem ? (
    <Badge tone="bad">Problem</Badge>
  ) : (
    <Badge tone="good">Działa</Badge>
  );
}

function TextCard({
  title,
  hint,
  value,
  single,
  save,
}: {
  title: string;
  hint: string;
  value: string;
  single?: boolean;
  save: (value: string) => Promise<unknown>;
}) {
  const [text, setText] = useState(value);
  const saving = useMutation({
    mutationFn: () => save(text),
    onSuccess: () => toast.success("Zapisano"),
  });
  const error = (saving.error as ApiError | null)?.fields?.email;
  // The way it is saved, so the button knows when there is nothing new.
  const same = (single ? text.toLowerCase() : text).trim() === value;
  const Control = single ? Input : Textarea;
  return (
    <Card>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          saving.mutate();
        }}
      >
        <CardTitle hint={hint}>{title}</CardTitle>
        <Control
          aria-label={title}
          aria-invalid={error ? true : undefined}
          value={text}
          placeholder={single ? "ty@example.com" : "Pozdrawiam,\nImię i firma"}
          onChange={(event: { target: { value: string } }) =>
            setText(event.target.value)
          }
        />
        {error && <p className="mt-1.5 text-destructive">{error}</p>}
        <div className="mt-3 flex justify-end">
          <Button type="submit" busy={saving.isPending} disabled={same}>
            Zapisz
          </Button>
        </div>
      </form>
    </Card>
  );
}

function KeyCard({
  name,
  title,
  hint,
  help,
  state,
  children,
}: {
  name: "openai" | "youtube";
  title: string;
  hint: string;
  help: ReactNode;
  state: KeyState;
  children?: ReactNode;
}) {
  const [editing, setEditing] = useState(false);
  const [key, setKey] = useState("");
  const answer = ({ problem }: { problem: string | null }) =>
    problem ? toast.warning(problem) : toast.success("Klucz działa");
  const save = useMutation({
    mutationFn: () =>
      api.put<{ problem: string | null }>(`/settings/keys/${name}`, { key }),
    onSuccess: (result) => {
      answer(result);
      setKey("");
      setEditing(false);
    },
    meta: { silent: true },
  });
  const check = useMutation({
    mutationFn: () =>
      api.post<{ problem: string | null }>(`/settings/keys/${name}/check`),
    onSuccess: answer,
  });
  return (
    <Card>
      <CardTitle hint={hint} action={<State value={state} />}>
        {title}
      </CardTitle>
      {state && !editing ? (
        <div className="grid gap-3">
          <p>
            <span className="font-mono">••••{state.hint}</span>
            <span className="text-muted-foreground">
              , sprawdzony {formatDateTime(state.checked)}
            </span>
          </p>
          {state.problem && <Notice tone="bad">{state.problem}</Notice>}
          <div className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              size="sm"
              busy={check.isPending}
              onClick={() => check.mutate()}
            >
              Sprawdź
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setEditing(true)}
            >
              Zmień
            </Button>
            <Remove
              what={title}
              path={`/settings/keys/${name}`}
              text="Zadania, które go potrzebują, będą czekać na nowy klucz."
            />
          </div>
        </div>
      ) : (
        <form
          className="grid gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            save.mutate();
          }}
        >
          <Field label="Klucz" hint={help} error={save.error?.message}>
            {(field) => (
              <Input
                {...field}
                type="password"
                autoComplete="off"
                value={key}
                onChange={(event) => setKey(event.target.value)}
              />
            )}
          </Field>
          <div className="flex gap-2">
            <Button type="submit" busy={save.isPending} disabled={!key.trim()}>
              Sprawdź i zapisz
            </Button>
            {state && (
              <Button variant="ghost" onClick={() => setEditing(false)}>
                Anuluj
              </Button>
            )}
          </div>
        </form>
      )}
      {children}
    </Card>
  );
}

function AiLimit({ settings }: { settings: Settings }) {
  const saved = settings.ai_limit === null ? "" : String(settings.ai_limit);
  const [limit, setLimit] = useState(saved);
  const save = useMutation({
    mutationFn: () =>
      api.put("/settings/ai-limit", {
        dollars: limit.trim() === "" ? null : limit.replace(",", "."),
      }),
    onSuccess: () => toast.success("Zapisano"),
  });
  return (
    <form
      className="mt-5 border-t pt-4"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      <Field
        label="Miesięczny limit w dolarach"
        hint={`W tym miesiącu wydano około ${settings.ai_spent.toFixed(2)} USD. Puste pole oznacza brak limitu.`}
        error={save.error ? "Wpisz kwotę, np. 20" : undefined}
      >
        {(field) => (
          <div className="flex gap-2">
            <Input
              {...field}
              inputMode="decimal"
              className="max-w-32"
              value={limit}
              onChange={(event) => setLimit(event.target.value)}
            />
            <Button
              type="submit"
              variant="outline"
              busy={save.isPending}
              disabled={limit === saved}
            >
              Zapisz
            </Button>
          </div>
        )}
      </Field>
    </form>
  );
}

function Remove({
  what,
  path,
  text,
}: {
  what: string;
  path: string;
  text: string;
}) {
  const remove = useMutation({
    mutationFn: () => api.delete(path),
    meta: { silent: true },
  });
  return (
    <Confirm
      title={`Usunąć: ${what}?`}
      action="Usuń"
      destructive
      onConfirm={() => remove.mutateAsync()}
      trigger={
        <Button variant="ghost" size="sm">
          Usuń
        </Button>
      }
    >
      {text}
    </Confirm>
  );
}

const emptyAccount = {
  kind: "gmail" as "gmail" | "custom",
  sender: "",
  email: "",
  login: "",
  password: "",
  smtp_host: "",
  smtp_port: "465",
  smtp_security: "ssl",
  imap_host: "",
  imap_port: "993",
  imap_security: "ssl",
};

function MailCard({ account }: { account: MailAccount | null }) {
  const [editing, setEditing] = useState(false);
  const check = useMutation({
    mutationFn: () =>
      api.post<{ problem: string | null }>("/settings/mail/check"),
    onSuccess: ({ problem }) =>
      problem
        ? toast.warning(problem)
        : toast.success("Wysyłka i odbieranie działają"),
  });
  return (
    <Card>
      <CardTitle
        hint="Z tej skrzynki wychodzą oferty i w niej aplikacja szuka odpowiedzi."
        action={<State value={account} />}
      >
        Poczta
      </CardTitle>
      {account && !editing ? (
        <div className="grid gap-3">
          <p>
            <span className="font-medium">{account.sender}</span> &lt;
            {account.email}&gt;
            <span className="text-muted-foreground">
              , {account.kind === "gmail" ? "Gmail" : account.smtp_host},
              sprawdzona {formatDateTime(account.checked)}
            </span>
          </p>
          {account.problem && <Notice tone="bad">{account.problem}</Notice>}
          <div className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              size="sm"
              busy={check.isPending}
              onClick={() => check.mutate()}
            >
              Sprawdź
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setEditing(true)}
            >
              Zmień
            </Button>
            <Remove
              what="Poczta"
              path="/settings/mail"
              text="Wysyłka i odczyt odpowiedzi staną do czasu podłączenia innej skrzynki."
            />
          </div>
        </div>
      ) : (
        <MailForm account={account} done={() => setEditing(false)} />
      )}
    </Card>
  );
}

function MailForm({
  account,
  done,
}: {
  account: MailAccount | null;
  done: () => void;
}) {
  const [form, setForm] = useState({
    ...emptyAccount,
    ...(account && {
      kind: account.kind,
      sender: account.sender,
      email: account.email,
      login: account.login === account.email ? "" : account.login,
      ...(account.kind === "custom" && {
        smtp_host: account.smtp_host,
        smtp_port: String(account.smtp_port),
        smtp_security: account.smtp_security,
        imap_host: account.imap_host,
        imap_port: String(account.imap_port),
        imap_security: account.imap_security,
      }),
    }),
  });
  const set = (changes: Partial<typeof form>) =>
    setForm((old) => ({ ...old, ...changes }));
  const save = useMutation({
    mutationFn: () => {
      const { kind, sender, email, password, login, ...servers } = form;
      const base = { kind, sender, email, password: password || null };
      return api.put(
        "/settings/mail",
        kind === "gmail" ? base : { ...base, login, ...servers },
      );
    },
    onSuccess: () => {
      toast.success("Skrzynka działa i została zapisana");
      done();
    },
    meta: { silent: true },
  });
  const fields = (save.error as ApiError | null)?.fields ?? {};
  const text = (
    name: Exclude<keyof typeof form, "kind">,
    label: string,
    extra: {
      hint?: ReactNode;
      optional?: boolean;
      type?: string;
      placeholder?: string;
      className?: string;
    } = {},
  ) => (
    <Field
      label={label}
      hint={extra.hint}
      optional={extra.optional}
      error={fields[name]}
      className={extra.className}
    >
      {(field) => (
        <Input
          {...field}
          type={extra.type}
          autoComplete="off"
          placeholder={extra.placeholder}
          value={form[name]}
          onChange={(event) => set({ [name]: event.target.value })}
        />
      )}
    </Field>
  );
  const server = (side: "smtp" | "imap", label: string, host: string) => (
    <div className="grid gap-4 sm:grid-cols-[1fr_6rem_10rem]">
      {text(`${side}_host`, label, { placeholder: host })}
      {text(`${side}_port`, "Port")}
      <Field label="Szyfrowanie">
        {(field) => (
          <Select
            {...field}
            value={form[`${side}_security`]}
            onChange={(value) =>
              set({
                [`${side}_security`]: value,
                [`${side}_port`]: {
                  smtp: { ssl: "465", starttls: "587" },
                  imap: { ssl: "993", starttls: "143" },
                }[side][value as "ssl" | "starttls"],
              })
            }
            options={[
              { value: "ssl", label: "SSL/TLS" },
              { value: "starttls", label: "STARTTLS" },
            ]}
          />
        )}
      </Field>
    </div>
  );
  return (
    <form
      className="grid gap-4"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      <div
        role="radiogroup"
        aria-label="Rodzaj skrzynki"
        className="grid w-full max-w-sm grid-cols-2 gap-1 rounded-lg bg-muted p-1"
      >
        {(["gmail", "custom"] as const).map((kind) => (
          <button
            key={kind}
            type="button"
            role="radio"
            aria-checked={form.kind === kind}
            onClick={() => set({ kind })}
            className="h-8 rounded-md font-medium text-muted-foreground outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-checked:bg-card aria-checked:text-foreground aria-checked:shadow-sm"
          >
            {kind === "gmail" ? "Gmail" : "Własna domena"}
          </button>
        ))}
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        {text("sender", "Nazwa nadawcy", {
          hint: "Tę nazwę zobaczy twórca.",
          placeholder: "Anna z Firmy",
        })}
        {text("email", "Adres e-mail", { placeholder: "ty@example.com" })}
        {text(
          "password",
          form.kind === "gmail" ? "Hasło aplikacji" : "Hasło do skrzynki",
          {
            type: "password",
            hint:
              form.kind === "gmail" ? (
                <>
                  To nie jest zwykłe hasło. Włącz weryfikację dwuetapową i{" "}
                  <Link to="https://myaccount.google.com/apppasswords">
                    utwórz hasło aplikacji
                  </Link>
                  .
                </>
              ) : account ? (
                "Zostaw puste, aby nie zmieniać."
              ) : undefined,
          },
        )}
        {form.kind === "custom" &&
          text("login", "Login", {
            optional: true,
            hint: "Gdy jest inny niż adres e-mail.",
          })}
      </div>
      {form.kind === "custom" && (
        <>
          {server("smtp", "Serwer wysyłki (SMTP)", "smtp.example.com")}
          {server("imap", "Serwer odbierania (IMAP)", "imap.example.com")}
        </>
      )}
      {save.error && <Notice tone="bad">{save.error.message}</Notice>}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" busy={save.isPending}>
          Sprawdź i zapisz
        </Button>
        {account && (
          <Button variant="ghost" onClick={done}>
            Anuluj
          </Button>
        )}
        <span className="text-[13px] text-muted-foreground">
          Sprawdzenie loguje się do skrzynki i niczego nie wysyła.
        </span>
      </div>
    </form>
  );
}
