import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { Button } from "@/components/ui/button";
import { Confirm } from "@/components/ui/dialog";
import { Field, Select, Textarea } from "@/components/ui/form";
import {
  Badge,
  Card,
  CardTitle,
  Notice,
  type Tone,
} from "@/components/ui/layout";
import { api } from "@/lib/api";
import type {
  Conversation,
  ConversationDetails,
  Inbox,
  Intent,
  Message,
  ReplyNotice,
} from "@/lib/types";
import { formatDateTime, plural } from "@/lib/utils";
import { MailText } from "./MailText";

const intents: Record<Intent, { label: string; tone: Tone }> = {
  accept: { label: "Zgoda", tone: "good" },
  decline: { label: "Odmowa", tone: "neutral" },
  question: { label: "Pytanie", tone: "warn" },
  own_price: { label: "Własne warunki", tone: "warn" },
  opt_out: { label: "Prośba, by nie pisać", tone: "bad" },
  unclear: { label: "Niejasna", tone: "warn" },
};

/** What the AI understood, or the question whether a mail belongs here at all. */
export function ReplyNotes({ message: m }: { message: Message }) {
  const decide = useMutation({
    mutationFn: (action: "confirm" | "reject") =>
      api.post(`/messages/${m.id}/${action}`),
  });
  if (m.kind !== "reply") return null;
  if (m.doubt)
    return (
      <Notice
        action={
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              disabled={decide.isPending}
              onClick={() => decide.mutate("confirm")}
            >
              Należy do tej rozmowy
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={decide.isPending}
              onClick={() => decide.mutate("reject")}
            >
              To coś innego
            </Button>
          </div>
        }
      >
        {m.doubt}
      </Notice>
    );
  return (
    <div className="flex flex-wrap items-center gap-2 text-[13px] text-muted-foreground">
      {m.intent ? (
        <Badge tone={intents[m.intent].tone}>{intents[m.intent].label}</Badge>
      ) : (
        <Badge>AI jeszcze nie oceniło</Badge>
      )}
      {m.summary && <span>{m.summary}</span>}
      {m.from_email && <span>Nadawca: {m.from_email}</span>}
    </div>
  );
}

/** A text prepared by the AI. Nothing leaves before the user approves it. */
export function Draft({
  message: m,
  path,
}: {
  message: Message;
  path: string;
}) {
  const [body, setBody] = useState(m.body);
  const approve = useMutation({
    mutationFn: () => api.post(`${path}/drafts/${m.id}/approve`, { body }),
  });
  return (
    <form
      className="grid gap-3 rounded-lg border bg-card p-4"
      onSubmit={(event) => {
        event.preventDefault();
        approve.mutate();
      }}
    >
      {m.warning && <Notice>{m.warning}</Notice>}
      <Field label="Treść" hint="Stopka zostanie dodana sama.">
        {(field) => (
          <Textarea
            {...field}
            value={body}
            onChange={(event) => setBody(event.target.value)}
          />
        )}
      </Field>
      <div className="flex justify-end">
        <Button type="submit" busy={approve.isPending} disabled={!body.trim()}>
          Zatwierdź i wyślij
        </Button>
      </div>
    </form>
  );
}

/** What the user can do when a creator has answered. */
export function Decision({
  conversation: c,
  path,
}: {
  conversation: ConversationDetails;
  path: string;
}) {
  const [body, setBody] = useState("");
  const answer = useMutation({
    mutationFn: () => api.post(`${path}/answer`, { body }),
    onSuccess: () => setBody(""),
  });
  const offer = useMutation({ mutationFn: () => api.post(`${path}/offer`) });
  const finish = (outcome: "accepted" | "taken_over") =>
    api.post(`${path}/outcome`, { outcome });
  const asked = c.messages.some((m) => m.kind === "reply" && !m.doubt);
  if (c.status !== "decision" || !asked) return null;
  const draft = c.messages.some((m) => m.state === "draft");
  return (
    <Card>
      <CardTitle
        hint={
          draft
            ? "Zatwierdź szkic powyżej albo wybierz coś innego. Szkic wtedy przepadnie."
            : "Do czasu Twojej decyzji nic nie wyjdzie do twórcy."
        }
      >
        Twoja decyzja
      </CardTitle>
      <form
        className="grid gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          answer.mutate();
        }}
      >
        <Field label="Własna odpowiedź" hint="Stopka zostanie dodana sama.">
          {(field) => (
            <Textarea
              {...field}
              value={body}
              onChange={(event) => setBody(event.target.value)}
            />
          )}
        </Field>
        <div className="flex flex-wrap gap-2">
          <Button type="submit" busy={answer.isPending} disabled={!body.trim()}>
            Wyślij odpowiedź
          </Button>
          <Button
            variant="outline"
            busy={offer.isPending}
            onClick={() => offer.mutate()}
          >
            Przygotuj kolejną ofertę
          </Button>
          <Confirm
            title="Oznaczyć jako zgodę?"
            action="To zgoda"
            onConfirm={() => finish("accepted")}
            trigger={<Button variant="outline">Twórca się zgodził</Button>}
          >
            Automat zakończy rozmowę. Dalej piszesz z twórcą ze swojej poczty.
          </Confirm>
          <Confirm
            title="Przejąć rozmowę?"
            action="Przejmij"
            onConfirm={() => finish("taken_over")}
            trigger={<Button variant="ghost">Odpiszę z własnej poczty</Button>}
          >
            Aplikacja nie wyśle już w tej rozmowie żadnej wiadomości.
          </Confirm>
        </div>
      </form>
    </Card>
  );
}

const examples = {
  reply: "Odpowiedź twórcy",
  auto: "Automatyczna odpowiedź, np. urlop",
  bounce: "Mail nie dotarł",
};

/** Acting as the creator in a test conversation. */
export function Simulation({
  conversation: c,
  path,
}: {
  conversation: ConversationDetails;
  path: string;
}) {
  const [kind, setKind] = useState<keyof typeof examples>("reply");
  const [body, setBody] = useState("");
  const simulate = useMutation({
    mutationFn: () => api.post(`${path}/simulate`, { kind, body }),
    onSuccess: () => setBody(""),
  });
  const skip = useMutation({
    mutationFn: () => api.post(`${path}/skip-week`),
  });
  if (c.mode !== "test" || !c.messages.some((m) => m.state === "sent"))
    return null;
  return (
    <Card className="border-dashed">
      <CardTitle
        hint="Tylko w rozmowie testowej. Aplikacja zareaguje tak, jak na prawdziwy mail."
        action={
          <Button
            variant="outline"
            size="sm"
            busy={skip.isPending}
            onClick={() => skip.mutate()}
          >
            Przesuń o 7 dni
          </Button>
        }
      >
        Odegraj twórcę
      </CardTitle>
      <form
        className="grid gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          simulate.mutate();
        }}
      >
        <Field label="Co przychodzi">
          {(field) => (
            <Select
              {...field}
              className="sm:w-80"
              value={kind}
              onChange={(value) => setKind(value as keyof typeof examples)}
              options={Object.entries(examples).map(([value, label]) => ({
                value,
                label,
              }))}
            />
          )}
        </Field>
        {kind === "reply" && (
          <Field label="Treść maila">
            {(field) => (
              <Textarea
                {...field}
                placeholder="Np. Dziękuję, ale to dla mnie za mało."
                value={body}
                onChange={(event) => setBody(event.target.value)}
              />
            )}
          </Field>
        )}
        <div>
          <Button
            type="submit"
            busy={simulate.isPending}
            disabled={kind === "reply" && !body.trim()}
          >
            Symuluj
          </Button>
        </div>
      </form>
    </Card>
  );
}

/** Creators who agreed, until the user has seen it. */
export function Notices() {
  const list = useQuery({
    queryKey: ["notices"],
    queryFn: () => api.get<ReplyNotice[]>("/notices"),
    refetchInterval: 15_000,
  });
  const seen = useMutation({
    mutationFn: (id: number) => api.post(`/notices/${id}/seen`),
  });
  return list.data
    ?.filter((n) => !n.seen)
    .map((n) => (
      <Notice
        key={n.id}
        tone="good"
        action={
          <div className="flex flex-wrap gap-2">
            <Button asChild size="sm">
              <Link
                to={`/rozmowy/${n.conversation_id}`}
                onClick={() => seen.mutate(n.id)}
              >
                Zobacz rozmowę
              </Link>
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled={seen.isPending}
              onClick={() => seen.mutate(n.id)}
            >
              Ukryj
            </Button>
          </div>
        }
      >
        <p className="font-medium">{n.title}</p>
        {n.mail === "failed" && (
          <p>Mail z powiadomieniem nie wyszedł. {n.error}</p>
        )}
      </Notice>
    ));
}

/** Conversations of the current mode in which nothing happens without the user. */
export function Waiting() {
  const list = useQuery({
    queryKey: ["conversations", "waiting"],
    queryFn: () =>
      api.get<{ counts: { decision?: number }; rows: Conversation[] }>(
        "/conversations?status=decision",
      ),
    refetchInterval: 15_000,
  });
  const count = list.data?.counts.decision ?? 0;
  if (!list.data || !count) return null;
  return (
    <Card>
      <CardTitle
        hint={`${plural(count, "rozmowa stoi", "rozmowy stoją", "rozmów stoi")}, dopóki nie zdecydujesz.`}
        action={
          count > 5 && (
            <Button asChild size="sm" variant="outline">
              <Link to="/rozmowy">Wszystkie rozmowy</Link>
            </Button>
          )
        }
      >
        Czekają na Twoją decyzję
      </CardTitle>
      <ul className="grid gap-1">
        {list.data.rows.slice(0, 5).map((row) => (
          <li key={row.id}>
            <Link
              to={`/rozmowy/${row.id}`}
              className="block rounded-md px-2 py-2 outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50"
            >
              <span className="block font-medium break-words">
                {row.channel}, {row.product}
              </span>
              <span className="block text-[13px] text-muted-foreground">
                {row.need}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** The state of reading the mailbox, and answers that fit no single conversation. */
export function InboxStatus() {
  const inbox = useQuery({
    queryKey: ["inbox"],
    queryFn: () => api.get<Inbox>("/inbox"),
    refetchInterval: 15_000,
  });
  if (!inbox.data) return null;
  const { mailbox, strays } = inbox.data;
  return (
    <>
      {mailbox?.problem && (
        <Notice
          tone="bad"
          action={
            <Button asChild size="sm" variant="outline">
              <Link to="/ustawienia">Ustawienia poczty</Link>
            </Button>
          }
        >
          Nie da się sprawdzić odpowiedzi twórców, więc ponowienia czekają.{" "}
          {mailbox.problem}
        </Notice>
      )}
      {mailbox && !mailbox.problem && !mailbox.folders.includes("sent") && (
        <Notice>
          W skrzynce nie ma folderu wysłanych, więc aplikacja nie zauważy, że
          odpisujesz twórcy ze swojej poczty. Zakończ wtedy rozmowę w panelu.
        </Notice>
      )}
      {strays.map((mail) => (
        <Stray key={mail.id} mail={mail} />
      ))}
    </>
  );
}

function Stray({ mail }: { mail: Inbox["strays"][number] }) {
  const [chosen, setChosen] = useState("");
  const act = useMutation({
    mutationFn: (action: "assign" | "ignore") =>
      api.post(
        `/inbox/${mail.id}/${action}`,
        action === "assign" ? { conversation_id: Number(chosen) } : {},
      ),
  });
  return (
    <Card>
      <CardTitle
        hint={`${mail.from_name ? `${mail.from_name}, ` : ""}${mail.from_email}, ${formatDateTime(mail.at)}`}
      >
        Czyja to odpowiedź?
      </CardTitle>
      <MailText subject={mail.subject} text={mail.body} />
      <div className="mt-3 flex flex-wrap gap-2">
        <Select
          aria-label="Rozmowa, do której należy mail"
          className="sm:w-80"
          placeholder="Wybierz rozmowę"
          value={chosen}
          onChange={setChosen}
          options={mail.candidates.map((c) => ({
            value: String(c.id),
            label: `${c.creator}, ${c.product}`,
          }))}
        />
        <Button
          disabled={!chosen || act.isPending}
          onClick={() => act.mutate("assign")}
        >
          Przypisz
        </Button>
        <Button
          variant="ghost"
          disabled={act.isPending}
          onClick={() => act.mutate("ignore")}
        >
          To nie odpowiedź
        </Button>
      </div>
    </Card>
  );
}
