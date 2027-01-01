import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import {
  Check,
  CircleHelp,
  ExternalLink,
  Minus,
  Search,
  Users,
  X,
} from "lucide-react";
import { useDeferredValue, useState } from "react";
import { toast } from "sonner";
import { api, type ApiError } from "@/lib/api";
import { languageName } from "@/lib/criteria";
import type { Contact, Evaluation, Result, Verdict } from "@/lib/types";
import { cn, formatDate, formatNumber } from "@/lib/utils";
import { Button } from "./ui/button";
import { Dialog } from "./ui/dialog";
import { Input } from "./ui/form";
import { Badge, Empty, Loading, Notice, type Tone } from "./ui/layout";

const verdicts: Record<Verdict, { label: string; tab: string; tone: Tone }> = {
  match: { label: "Pasuje", tab: "Pasują", tone: "good" },
  review: { label: "Do sprawdzenia", tab: "Do sprawdzenia", tone: "warn" },
  no_match: { label: "Nie pasuje", tab: "Nie pasują", tone: "neutral" },
  waiting: { label: "Oceniany", tab: "W trakcie oceny", tone: "neutral" },
};

type Answer = {
  counts: Partial<Record<Verdict, number>>;
  rows: Evaluation[];
  page_size: number;
};

/** Evaluated creators of a product or of a single search. */
export function CreatorList({
  product,
  search,
}: {
  product?: number;
  search?: number;
}) {
  const [status, setStatus] = useState<Verdict | null>(null);
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | null>(null);
  const text = useDeferredValue(q);
  const params = new URLSearchParams({ q: text, page: String(page) });
  if (product) params.set("product", String(product));
  if (search) params.set("search", String(search));
  if (status) params.set("status", status);
  const list = useQuery({
    queryKey: ["evaluations", params.toString()],
    queryFn: () => api.get<Answer>(`/evaluations?${params}`),
    placeholderData: keepPreviousData,
    refetchInterval: 4000,
  });
  const counts = list.data?.counts ?? {};
  const all = Object.values(counts).reduce((a, b) => a + b, 0);
  const shown = status ? (counts[status] ?? 0) : all;
  const pages = Math.ceil(shown / (list.data?.page_size ?? 50));
  const tab = (value: Verdict | null, label: string, count: number) => (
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
    <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="-mx-1 flex max-w-full gap-1 overflow-x-auto p-1">
          {tab(null, "Wszyscy", all)}
          {(Object.keys(verdicts) as Verdict[])
            .filter((v) => v !== "waiting" || counts.waiting)
            .map((v) => tab(v, verdicts[v].tab, counts[v] ?? 0))}
        </div>
        <div className="relative w-full sm:w-56">
          <Search className="absolute top-2.5 left-3 size-4 text-muted-foreground" />
          <Input
            type="search"
            aria-label="Szukaj po nazwie kanału"
            placeholder="Nazwa kanału"
            className="pl-9"
            value={q}
            onChange={(event) => {
              setQ(event.target.value);
              setPage(1);
            }}
          />
        </div>
      </div>
      {list.isPending && <Loading />}
      {list.isError && <Notice tone="bad">{list.error.message}</Notice>}
      {list.data &&
        (list.data.rows.length ? (
          <ul className="divide-y overflow-hidden rounded-xl border bg-card">
            {list.data.rows.map((row) => (
              <li key={row.id}>
                <button
                  type="button"
                  onClick={() => setOpen(row.id)}
                  className="flex w-full items-center gap-3 px-4 py-3 text-left outline-none hover:bg-accent/50 focus-visible:bg-accent"
                >
                  <Avatar row={row} />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">
                      {row.name}
                    </span>
                    <span className="block truncate text-[13px] text-muted-foreground">
                      {[
                        row.subscribers !== null &&
                          `${formatNumber(row.subscribers)} subskrypcji`,
                        row.summary || reasonOf(row),
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  </span>
                  <span className="grid shrink-0 justify-items-end gap-1 sm:flex sm:items-center">
                    {!product && !search && (
                      <span className="hidden max-w-40 truncate text-muted-foreground lg:block">
                        {row.product}
                      </span>
                    )}
                    {row.status !== "no_match" && row.status !== "waiting" && (
                      <ContactBadge contact={row.contact} />
                    )}
                    <Badge tone={verdicts[row.status].tone}>
                      {verdicts[row.status].label}
                    </Badge>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <Empty
            icon={Users}
            title={all || q ? "Nikogo tu nie ma" : "Nie ma jeszcze twórców"}
          >
            {all || q
              ? "Zmień filtr albo wpisz inną nazwę."
              : "Pojawią się tu po wyszukiwaniu, razem z oceną i jej uzasadnieniem."}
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
      {open !== null && <CreatorDialog id={open} close={() => setOpen(null)} />}
    </div>
  );
}

function reasonOf(row: Evaluation) {
  const bad = row.results.find((r) => r.required && r.status === "not_met");
  return bad?.reason;
}

function Avatar({ row }: { row: Evaluation }) {
  const [broken, setBroken] = useState(false);
  return row.avatar && !broken ? (
    <img
      src={row.avatar}
      alt=""
      loading="lazy"
      referrerPolicy="no-referrer"
      onError={() => setBroken(true)}
      className="size-9 shrink-0 rounded-full bg-muted"
    />
  ) : (
    <span
      aria-hidden
      className="grid size-9 shrink-0 place-items-center rounded-full bg-accent font-medium"
    >
      {row.name.slice(0, 1).toUpperCase()}
    </span>
  );
}

function ContactBadge({ contact }: { contact: Evaluation["contact"] }) {
  if (contact === "certain") return null;
  return (
    <Badge tone={contact === "doubtful" ? "warn" : "neutral"}>
      {contact === "doubtful" ? "Niepewny adres" : "Brak adresu"}
    </Badge>
  );
}

export function CreatorDialog({
  id,
  close,
}: {
  id: number;
  close: () => void;
}) {
  const query = useQuery({
    queryKey: ["evaluations", "one", id],
    queryFn: () => api.get<Evaluation>(`/evaluations/${id}`),
    refetchInterval: 4000,
  });
  const row = query.data;
  const decide = useMutation({
    mutationFn: (decision: Evaluation["decision"]) =>
      api.put(`/evaluations/${id}/decision`, { decision }),
  });
  const again = useMutation({
    mutationFn: () => api.post(`/evaluations/${id}/again`),
    onSuccess: () => toast.success("Ocena ruszyła od nowa"),
  });
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && close()}
      title={row?.name ?? "Twórca"}
      hint={row && `Ocena dla produktu ${row.product}`}
      className="max-w-2xl"
    >
      {query.isError && <Notice tone="bad">{query.error.message}</Notice>}
      {!row && !query.isError && <Loading />}
      {row && (
        <>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <Badge tone={verdicts[row.status].tone}>
              {verdicts[row.status].label}
              {row.decision && " (Twoja decyzja)"}
            </Badge>
            <a
              href={row.url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-primary underline underline-offset-2"
            >
              {row.handle || "Kanał"} <ExternalLink className="size-3.5" />
            </a>
            <span className="text-muted-foreground">
              {row.subscribers === null
                ? "Ukryta liczba subskrypcji"
                : `${formatNumber(row.subscribers)} subskrypcji`}
              {row.latest && `, ostatni film ${formatDate(row.latest)}`}
            </span>
          </div>
          {row.gone && (
            <Notice>Ten kanał już nie istnieje albo jego dane wygasły.</Notice>
          )}
          {row.summary && <p>{row.summary}</p>}
          <section>
            <h3 className="mb-2 font-semibold">Wymagania</h3>
            {row.results.length === 0 && (
              <p className="text-muted-foreground">Ocena jeszcze trwa.</p>
            )}
            <ul className="grid gap-3">
              {row.results.map((result, index) => (
                <ResultRow key={index} result={result} />
              ))}
            </ul>
          </section>
          <Contacts row={row} />
          <div className="flex flex-wrap items-center gap-2 border-t pt-4">
            {row.decision ? (
              <Button
                variant="outline"
                busy={decide.isPending}
                onClick={() => decide.mutate(null)}
              >
                Cofnij moją decyzję
              </Button>
            ) : (
              <>
                {row.verdict !== "match" && (
                  <Button
                    busy={decide.isPending}
                    onClick={() => decide.mutate("match")}
                  >
                    Oznacz jako pasujący
                  </Button>
                )}
                {row.verdict !== "no_match" && (
                  <Button
                    variant="outline"
                    busy={decide.isPending}
                    onClick={() => decide.mutate("no_match")}
                  >
                    Odrzuć
                  </Button>
                )}
              </>
            )}
            <Button
              variant="ghost"
              busy={again.isPending}
              disabled={row.verdict === "waiting"}
              onClick={() => again.mutate()}
            >
              Oceń ponownie
            </Button>
          </div>
        </>
      )}
    </Dialog>
  );
}

const marks = {
  met: { icon: Check, text: "Spełnia", className: "text-primary" },
  not_met: { icon: X, text: "Nie spełnia", className: "text-destructive" },
  unknown: { icon: CircleHelp, text: "Nie wiadomo", className: "text-warning" },
  skipped: {
    icon: Minus,
    text: "Nie sprawdzano",
    className: "text-muted-foreground",
  },
};

function ResultRow({ result }: { result: Result }) {
  const mark = marks[result.status];
  const label =
    result.kind === "language"
      ? `Język: ${result.label.replace("Język: ", "").split(", ").map(languageName).join(" lub ")}`
      : result.label;
  return (
    <li className="flex gap-2.5">
      <mark.icon
        className={cn("mt-0.5 size-4 shrink-0", mark.className)}
        aria-label={mark.text}
      />
      <div className="min-w-0 break-words">
        <p className="font-medium">
          {label}
          {!result.required && (
            <span className="font-normal text-muted-foreground">
              {" "}
              (dodatkowe)
            </span>
          )}
        </p>
        <p className="text-muted-foreground">{result.reason}</p>
        {result.quote && (
          <blockquote className="mt-1 border-l-2 pl-2.5 text-[13px] text-muted-foreground italic">
            {result.quote}
          </blockquote>
        )}
      </div>
    </li>
  );
}

function Contacts({ row }: { row: Evaluation }) {
  const [email, setEmail] = useState("");
  const add = useMutation({
    mutationFn: () =>
      api.post(`/creators/${row.creator_id}/contacts`, { email }),
    onSuccess: () => setEmail(""),
    meta: { silent: true },
  });
  const error = add.error as ApiError | null;
  return (
    <section>
      <h3 className="mb-2 font-semibold">Adresy</h3>
      {row.contacts.length === 0 && (
        <p className="text-muted-foreground">
          W opisach kanału i filmów nie ma adresu. Możesz wpisać go ręcznie.
        </p>
      )}
      <ul className="grid gap-2">
        {row.contacts.map((contact) => (
          <ContactRow key={contact.id} contact={contact} />
        ))}
      </ul>
      <form
        className="mt-3 flex gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          add.mutate();
        }}
      >
        <Input
          aria-label="Dodaj adres"
          placeholder="Dodaj adres ręcznie"
          value={email}
          aria-invalid={error ? true : undefined}
          onChange={(event) => setEmail(event.target.value)}
        />
        <Button
          type="submit"
          variant="outline"
          busy={add.isPending}
          disabled={!email.trim()}
        >
          Dodaj
        </Button>
      </form>
      {error && (
        <p className="mt-1.5 text-destructive">
          {error.fields.email ?? error.message}
        </p>
      )}
    </section>
  );
}

function ContactRow({ contact }: { contact: Contact }) {
  const accept = useMutation({
    mutationFn: (accepted: boolean) =>
      api.put(`/contacts/${contact.id}`, { accepted }),
  });
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg border px-3 py-2">
      <div className="min-w-0 flex-1 basis-56">
        <p
          className={cn(
            "font-medium break-all",
            contact.accepted === false && "line-through opacity-60",
          )}
        >
          {contact.email}
        </p>
        <p className="text-[13px] text-muted-foreground">
          {contact.business ? "Biznesowy" : "Ogólny"}, {contact.source}
          {contact.reason && contact.accepted === null && `. ${contact.reason}`}
        </p>
      </div>
      {contact.usable ? (
        <Badge tone="good">Można pisać</Badge>
      ) : (
        <Badge tone={contact.accepted === false ? "neutral" : "warn"}>
          {contact.accepted === false ? "Odrzucony" : "Niepewny"}
        </Badge>
      )}
      <div className="flex gap-1">
        {!contact.usable && (
          <Button
            variant="outline"
            size="sm"
            busy={accept.isPending}
            onClick={() => accept.mutate(true)}
          >
            Zatwierdź
          </Button>
        )}
        {contact.accepted !== false && (
          <Button
            variant="ghost"
            size="sm"
            busy={accept.isPending}
            onClick={() => accept.mutate(false)}
          >
            Odrzuć
          </Button>
        )}
      </div>
    </li>
  );
}
