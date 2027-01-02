import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { toast } from "sonner";
import { api, type ApiError } from "@/lib/api";
import type { Mode, Sending } from "@/lib/types";
import { formatDate, formatDateTime, plural } from "@/lib/utils";
import { Button } from "./ui/button";
import { Dialog } from "./ui/dialog";
import { Field, Input, Textarea } from "./ui/form";
import { Badge, Card, CardTitle, Notice, type Tone } from "./ui/layout";

export const modes: Record<
  Mode,
  { label: string; badge: string; hint: string; tone: Tone }
> = {
  test: {
    label: "Testowy",
    badge: "Tryb testowy",
    hint: "Maile trafiają tylko do lokalnej skrzynki na tym komputerze.",
    tone: "neutral",
  },
  trial: {
    label: "Próbny",
    badge: "Tryb próbny",
    hint: "Prawdziwe maile, ale tylko na adresy, które wpiszesz poniżej.",
    tone: "warn",
  },
  live: {
    label: "Prawdziwy",
    badge: "Prawdziwa wysyłka",
    hint: "Twórcy, którzy pasują, dostają pierwszą ofertę bez pytania.",
    tone: "good",
  },
};

export function useSending() {
  return useQuery({
    queryKey: ["sending"],
    queryFn: () => api.get<Sending>("/sending"),
    refetchInterval: 4000,
  });
}

function InboxLink({ to }: { to: string }) {
  return (
    <a
      href={to}
      target="_blank"
      rel="noreferrer"
      className="text-primary underline underline-offset-2"
    >
      Otwórz skrzynkę testową
    </a>
  );
}

/** What the sending does at the moment, with the button that stops it. */
export function SendingStatus() {
  const sending = useSending();
  const stop = useMutation({ mutationFn: () => api.post("/sending/pause") });
  const resume = useMutation({ mutationFn: () => api.post("/sending/resume") });
  const s = sending.data;
  if (!s) return null;
  const facts = [
    `W kolejce ${plural(s.queued, "wiadomość", "wiadomości", "wiadomości")}`,
    s.mode === "test"
      ? `przez ostatnią dobę wysłano ${s.sent}`
      : `przez ostatnią dobę wysłano ${s.sent} z ${s.daily_limit}`,
    s.next && !s.paused && `następna około ${formatDateTime(s.next)}`,
  ].filter(Boolean);
  return (
    <div className="grid gap-3">
      <Card className="flex flex-wrap items-center gap-x-4 gap-y-3 py-4">
        <Badge tone={s.paused ? "bad" : modes[s.mode].tone}>
          {s.paused ? "Wysyłka zatrzymana" : modes[s.mode].badge}
        </Badge>
        <p className="min-w-0 flex-1 basis-60">
          {facts.join(", ")}.{" "}
          {s.mode === "test" && <InboxLink to={s.test_inbox} />}
        </p>
        {s.paused ? (
          <Button
            size="sm"
            busy={resume.isPending}
            onClick={() => resume.mutate()}
          >
            Wznów wysyłkę
          </Button>
        ) : (
          <Button
            size="sm"
            variant="outline"
            busy={stop.isPending}
            onClick={() => stop.mutate()}
          >
            Zatrzymaj wysyłkę
          </Button>
        )}
      </Card>
      {s.paused && s.pause_reason && (
        <Notice tone="bad">{s.pause_reason}</Notice>
      )}
      {!s.paused && s.problem && (
        <Notice tone="bad">Wiadomości czekają. {s.problem}</Notice>
      )}
    </div>
  );
}

export function SendingCard() {
  const sending = useSending();
  const [asking, setAsking] = useState<number | null>(null);
  const turnOn = useMutation({
    mutationFn: (body: { mode: Mode; recipients?: number }) =>
      api.put("/sending/mode", body),
    onSuccess: (_, { mode }) => {
      setAsking(null);
      toast.success(`Włączono: ${modes[mode].badge.toLowerCase()}`);
    },
    onError: () => setAsking(null),
  });
  const resume = useMutation({ mutationFn: () => api.post("/sending/resume") });
  const ask = useMutation({
    mutationFn: () => api.get<{ recipients: number }>("/sending/recipients"),
    onSuccess: ({ recipients }) => setAsking(recipients),
  });
  const s = sending.data;
  if (!s) return null;
  return (
    <Card>
      <CardTitle hint="Tryb zmieniasz tylko Ty. Po instalacji działa testowy.">
        Wysyłka
      </CardTitle>
      {s.paused && (
        <Notice
          tone="bad"
          className="mb-4"
          action={
            <Button
              size="sm"
              variant="outline"
              busy={resume.isPending}
              onClick={() => resume.mutate()}
            >
              Wznów wysyłkę
            </Button>
          }
        >
          Wysyłka jest zatrzymana, także po zmianie trybu. {s.pause_reason}
        </Notice>
      )}
      <div
        role="radiogroup"
        aria-label="Tryb wysyłki"
        className="grid gap-2 md:grid-cols-3"
      >
        {(Object.keys(modes) as Mode[]).map((mode) => (
          <button
            key={mode}
            type="button"
            role="radio"
            aria-checked={s.mode === mode}
            disabled={turnOn.isPending || ask.isPending}
            onClick={() => {
              if (mode === s.mode) return;
              if (mode === "live") ask.mutate();
              else turnOn.mutate({ mode });
            }}
            className="grid content-start gap-1 rounded-lg border p-3 text-left outline-none hover:bg-accent/50 focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-checked:border-primary aria-checked:bg-success-soft"
          >
            <span className="font-medium">{modes[mode].label}</span>
            <span className="text-[13px] text-muted-foreground">
              {modes[mode].hint}
            </span>
          </button>
        ))}
      </div>
      {s.mode === "test" && (
        <p className="mt-3">
          <InboxLink to={s.test_inbox} />
        </p>
      )}
      <div className="mt-5 grid gap-5 border-t pt-4 md:grid-cols-2">
        <TrialEmails key={s.trial_emails.join()} saved={s.trial_emails} />
        <DailyLimit key={s.daily_limit} saved={s.daily_limit} />
      </div>
      <Dialog
        open={asking !== null}
        onOpenChange={(open) => !open && setAsking(null)}
        title="Włączyć prawdziwą wysyłkę?"
      >
        <p>
          {asking
            ? `Pierwszą ofertę dostanie ${plural(asking, "twórca", "twórców", "twórców")}, do ${s.daily_limit} dziennie.`
            : "Teraz nikt nie czeka na wiadomość."}{" "}
          Każdy kolejny twórca, który spełni wymagania, też dostanie ją bez
          pytania. Wysłanego maila nie da się cofnąć.
        </p>
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={() => setAsking(null)}>
            Anuluj
          </Button>
          <Button
            busy={turnOn.isPending}
            onClick={() => turnOn.mutate({ mode: "live", recipients: asking! })}
          >
            Włącz wysyłkę
          </Button>
        </div>
      </Dialog>
    </Card>
  );
}

function Saved({
  error,
  label,
  hint,
  busy,
  unchanged,
  save,
  children,
}: {
  error?: string;
  label: string;
  hint: string;
  busy: boolean;
  unchanged: boolean;
  save: () => void;
  children: (field: { id: string }) => ReactNode;
}) {
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        save();
      }}
    >
      <Field label={label} hint={hint} error={error}>
        {(field) => (
          <div className="flex items-start gap-2">
            {children(field)}
            <Button
              type="submit"
              variant="outline"
              busy={busy}
              disabled={unchanged}
            >
              Zapisz
            </Button>
          </div>
        )}
      </Field>
    </form>
  );
}

function TrialEmails({ saved }: { saved: string[] }) {
  const [text, setText] = useState(saved.join("\n"));
  const emails = text.split(/[\s,;]+/).filter(Boolean);
  const save = useMutation({
    mutationFn: () => api.put("/sending/trial-emails", { emails }),
    onSuccess: () => toast.success("Zapisano"),
    meta: { silent: true },
  });
  return (
    <Saved
      label="Dozwolone adresy w trybie próbnym"
      hint="Wpisz własne skrzynki, każdą w osobnym wierszu."
      error={
        save.error
          ? (Object.values((save.error as ApiError).fields ?? {})[0] ??
            save.error.message)
          : undefined
      }
      busy={save.isPending}
      unchanged={emails.join() === saved.join()}
      save={() => save.mutate()}
    >
      {(field) => (
        <Textarea
          {...field}
          className="min-h-9"
          rows={2}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
      )}
    </Saved>
  );
}

function DailyLimit({ saved }: { saved: number }) {
  const [limit, setLimit] = useState(String(saved));
  const save = useMutation({
    mutationFn: () =>
      api.put("/sending/limit", { daily_limit: Number(limit) || 0 }),
    onSuccess: () => toast.success("Zapisano"),
    meta: { silent: true },
  });
  return (
    <Saved
      label="Najwięcej wiadomości na dobę"
      hint="Pierwsze wiadomości i ponowienia rozkładają się na całą dobę. Zatwierdzone odpowiedzi wychodzą od razu."
      error={save.error ? "Wpisz liczbę od 1 do 500." : undefined}
      busy={save.isPending}
      unchanged={limit === String(saved)}
      save={() => save.mutate()}
    >
      {(field) => (
        <Input
          {...field}
          inputMode="numeric"
          className="max-w-24"
          value={limit}
          onChange={(event) => setLimit(event.target.value)}
        />
      )}
    </Saved>
  );
}

const reasons = {
  opt_out: "Prosił, by nie pisać",
  bounced: "Adres nie działa",
  manual: "Zablokowany ręcznie",
};

export function BlockedCard() {
  const [email, setEmail] = useState("");
  const list = useQuery({
    queryKey: ["blocked"],
    queryFn: () =>
      api.get<
        { email: string; reason: keyof typeof reasons; created: string }[]
      >("/blocked"),
  });
  const add = useMutation({
    mutationFn: () => api.post("/blocked", { email }),
    onSuccess: () => setEmail(""),
    meta: { silent: true },
  });
  const remove = useMutation({
    mutationFn: (address: string) =>
      api.delete(`/blocked/${encodeURIComponent(address)}`),
  });
  return (
    <Card>
      <CardTitle hint="Na te adresy nie wyjdzie żadna oferta, niezależnie od produktu.">
        Zablokowane adresy
      </CardTitle>
      <form
        className="flex items-start gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          add.mutate();
        }}
      >
        <Field
          label="Adres do zablokowania"
          className="max-w-sm flex-1"
          error={add.error ? "Wpisz poprawny adres e-mail." : undefined}
        >
          {(field) => (
            <Input
              {...field}
              value={email}
              placeholder="adres@example.com"
              onChange={(event) => setEmail(event.target.value)}
            />
          )}
        </Field>
        <Button
          type="submit"
          variant="outline"
          className="mt-6.5"
          busy={add.isPending}
          disabled={!email.trim()}
        >
          Zablokuj
        </Button>
      </form>
      {!!list.data?.length && (
        <ul className="mt-4 max-h-80 divide-y overflow-y-auto border-t">
          {list.data.map((row) => (
            <li
              key={row.email}
              className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2"
            >
              <span className="min-w-0 flex-1 basis-48 break-all">
                {row.email}
              </span>
              <span className="text-[13px] text-muted-foreground">
                {reasons[row.reason]}, {formatDate(row.created)}
              </span>
              <Button
                variant="ghost"
                size="sm"
                disabled={remove.isPending}
                onClick={() => remove.mutate(row.email)}
              >
                Odblokuj
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
