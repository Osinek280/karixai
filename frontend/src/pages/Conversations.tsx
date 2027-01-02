import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { MessagesSquare, Search } from "lucide-react";
import { useDeferredValue, useState } from "react";
import { Link, useNavigate } from "react-router";
import { InboxStatus } from "@/components/Replies";
import { modes, SendingStatus, useSending } from "@/components/Sending";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/form";
import {
  Badge,
  Empty,
  Loading,
  Notice,
  Page,
  type Tone,
} from "@/components/ui/layout";
import { api, type ApiError } from "@/lib/api";
import type {
  Conversation,
  ConversationStatus,
  Mode,
  Outcome,
} from "@/lib/types";
import { formatDateTime } from "@/lib/utils";
import { useProducts } from "./Products";

const statuses: Record<
  ConversationStatus,
  { label: string; tab: string; tone: Tone }
> = {
  decision: { label: "Wymaga decyzji", tab: "Wymagają decyzji", tone: "warn" },
  waiting: {
    label: "Czeka na odpowiedź",
    tab: "Czekają na odpowiedź",
    tone: "neutral",
  },
  queued: { label: "W kolejce", tab: "W kolejce", tone: "neutral" },
  closed: { label: "Zakończona", tab: "Zakończone", tone: "neutral" },
};

const outcomes: Record<Outcome, { label: string; tone: Tone }> = {
  accepted: { label: "Zgoda", tone: "good" },
  no_reply: { label: "Brak odpowiedzi", tone: "neutral" },
  offers_exhausted: { label: "Wyczerpane oferty", tone: "neutral" },
  opted_out: { label: "Nie chce wiadomości", tone: "neutral" },
  bounced: { label: "Adres nie działa", tone: "bad" },
  taken_over: { label: "Prowadzisz sam", tone: "neutral" },
  ended: { label: "Zakończona", tone: "neutral" },
};

export function StatusBadge({ row }: { row: Conversation }) {
  const { label, tone } = row.outcome
    ? outcomes[row.outcome]
    : statuses[row.status];
  return <Badge tone={tone}>{label}</Badge>;
}

type Answer = {
  mode: Mode;
  counts: Partial<Record<ConversationStatus, number>>;
  rows: Conversation[];
  page_size: number;
};

export function Conversations() {
  const [status, setStatus] = useState<ConversationStatus | null>(null);
  const [mode, setMode] = useState<Mode | null>(null);
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const text = useDeferredValue(q);
  const params = new URLSearchParams({ q: text, page: String(page) });
  if (status) params.set("status", status);
  if (mode) params.set("mode", mode);
  const list = useQuery({
    queryKey: ["conversations", params.toString()],
    queryFn: () => api.get<Answer>(`/conversations?${params}`),
    placeholderData: keepPreviousData,
    refetchInterval: 4000,
  });
  const counts = list.data?.counts ?? {};
  const all = Object.values(counts).reduce((a, b) => a + b, 0);
  const pages = Math.ceil(
    (status ? (counts[status] ?? 0) : all) / (list.data?.page_size ?? 50),
  );
  const tab = (
    value: ConversationStatus | null,
    label: string,
    count: number,
  ) => (
    <button
      key={label}
      type="button"
      aria-pressed={status === value}
      onClick={() => {
        setStatus(value);
        setPage(1);
      }}
      className="rounded-md px-3 py-1.5 whitespace-nowrap text-muted-foreground outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-pressed:bg-accent aria-pressed:font-medium aria-pressed:text-foreground"
    >
      {label} <span className="tabular-nums opacity-70">{count}</span>
    </button>
  );
  return (
    <Page
      title="Rozmowy"
      hint="Jedna rozmowa to jeden twórca i jeden produkt."
      action={<TrialConversation />}
    >
      <SendingStatus />
      <InboxStatus />
      <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-3">
        <div className="-mx-1 flex max-w-full gap-1 overflow-x-auto p-1">
          {tab(null, "Wszystkie", all)}
          {(Object.keys(statuses) as ConversationStatus[]).map((s) =>
            tab(s, statuses[s].tab, counts[s] ?? 0),
          )}
        </div>
        <div className="flex flex-wrap gap-3">
          <div className="relative w-full sm:w-64">
            <Search className="absolute top-2.5 left-3 size-4 text-muted-foreground" />
            <Input
              type="search"
              aria-label="Szukaj po kanale lub adresie"
              placeholder="Kanał lub adres"
              className="pl-9"
              value={q}
              onChange={(event) => {
                setQ(event.target.value);
                setPage(1);
              }}
            />
          </div>
          {list.data && (
            <Select
              aria-label="Tryb, w którym zaczęto rozmowę"
              className="w-52"
              value={list.data.mode}
              onChange={(value) => {
                setMode(value as Mode);
                setPage(1);
              }}
              options={[
                { value: "test", label: "Rozmowy testowe" },
                { value: "trial", label: "Rozmowy próbne" },
                { value: "live", label: "Prawdziwe rozmowy" },
              ]}
            />
          )}
        </div>
        {list.isPending && <Loading />}
        {list.isError && <Notice tone="bad">{list.error.message}</Notice>}
        {list.data &&
          (list.data.rows.length ? (
            <ul className="divide-y overflow-hidden rounded-xl border bg-card">
              {list.data.rows.map((row) => (
                <li key={row.id}>
                  <Link
                    to={`/rozmowy/${row.id}`}
                    className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-4 py-3 outline-none hover:bg-accent/50 focus-visible:bg-accent"
                  >
                    <span className="min-w-0 flex-1 basis-52">
                      <span className="block truncate font-medium">
                        {row.channel}
                      </span>
                      <span className="block truncate text-[13px] text-muted-foreground">
                        {row.need ?? `${row.product}, ${row.email}`}
                      </span>
                    </span>
                    {row.last_at && (
                      <span className="text-[13px] text-muted-foreground">
                        {row.last_direction === "in" ? "Odpowiedź" : "Wysłano"}{" "}
                        {formatDateTime(row.last_at)}
                      </span>
                    )}
                    <StatusBadge row={row} />
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <Empty
              icon={MessagesSquare}
              title={all || q ? "Nic tu nie ma" : "Nie ma jeszcze rozmów"}
            >
              {all || q
                ? "Zmień filtr albo wpisz inną nazwę."
                : "Rozmowa zaczyna się sama, gdy twórca spełnia wymagania i ma pewny adres."}
            </Empty>
          ))}
        {pages > 1 && (
          <div className="flex items-center justify-center gap-3">
            <Button
              variant="outline"
              size="sm"
              disabled={page === 1}
              onClick={() => setPage(page - 1)}
            >
              Poprzednia
            </Button>
            <span className="tabular-nums">
              {page} z {pages}
            </span>
            <Button
              variant="outline"
              size="sm"
              disabled={page >= pages}
              onClick={() => setPage(page + 1)}
            >
              Następna
            </Button>
          </div>
        )}
      </div>
    </Page>
  );
}

/** A way to see the whole conversation on the user's own address. */
function TrialConversation() {
  const sending = useSending();
  const products = useProducts();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({
    product: "",
    email: "",
    channel: "Próbny kanał",
  });
  const start = useMutation({
    mutationFn: () =>
      api.post<{ id: number }>("/conversations/trial", {
        product_id: Number(form.product || products.data?.[0]?.id),
        email: form.email,
        channel: form.channel,
      }),
    onSuccess: ({ id }) => navigate(`/rozmowy/${id}`),
    meta: { silent: true },
  });
  if (!sending.data || sending.data.mode === "live" || !products.data?.length)
    return null;
  const fields = (start.error as ApiError | null)?.fields ?? {};
  return (
    <>
      <Button
        variant="outline"
        onClick={() => {
          setOpen(true);
          setForm({
            ...form,
            email: form.email || sending.data.trial_emails[0] || "",
          });
        }}
      >
        Zacznij próbną rozmowę
      </Button>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title="Próbna rozmowa"
        hint={`Pierwsza oferta przyjdzie na podany adres tak, jak do twórcy. ${modes[sending.data.mode].badge}: ${
          sending.data.mode === "test"
            ? "mail trafi tylko do lokalnej skrzynki."
            : "adres musi być na liście dozwolonych w Ustawieniach."
        }`}
      >
        <form
          className="grid gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            start.mutate();
          }}
        >
          <Field label="Produkt">
            {(field) => (
              <Select
                {...field}
                value={form.product || String(products.data[0].id)}
                onChange={(product) => setForm({ ...form, product })}
                options={products.data.map((p) => ({
                  value: String(p.id),
                  label: p.name,
                }))}
              />
            )}
          </Field>
          <Field label="Twój adres" error={fields.email}>
            {(field) => (
              <Input
                {...field}
                value={form.email}
                onChange={(event) =>
                  setForm({ ...form, email: event.target.value })
                }
              />
            )}
          </Field>
          <Field label="Nazwa kanału w mailu" error={fields.channel}>
            {(field) => (
              <Input
                {...field}
                value={form.channel}
                onChange={(event) =>
                  setForm({ ...form, channel: event.target.value })
                }
              />
            )}
          </Field>
          {start.error && !Object.keys(fields).length && (
            <Notice tone="bad">{start.error.message}</Notice>
          )}
          <div className="flex justify-end">
            <Button
              type="submit"
              busy={start.isPending}
              disabled={!form.email.trim()}
            >
              Zacznij
            </Button>
          </div>
        </form>
      </Dialog>
    </>
  );
}
