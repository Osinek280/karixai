import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink } from "lucide-react";
import { Link, useParams } from "react-router";
import { MailText } from "@/components/MailText";
import { Decision, Draft, ReplyNotes, Simulation } from "@/components/Replies";
import { modes } from "@/components/Sending";
import { Button } from "@/components/ui/button";
import { Confirm } from "@/components/ui/dialog";
import {
  Badge,
  Loading,
  Notice,
  Page,
  type Tone,
} from "@/components/ui/layout";
import { api } from "@/lib/api";
import type { ConversationDetails, Message } from "@/lib/types";
import { cn, formatDateTime } from "@/lib/utils";
import { StatusBadge } from "./Conversations";

export function ConversationPage() {
  const { id } = useParams();
  const path = `/conversations/${id}`;
  const query = useQuery({
    queryKey: ["conversations", id],
    queryFn: () => api.get<ConversationDetails>(path),
    refetchInterval: 4000,
  });
  const c = query.data;
  return (
    <Page
      title={c?.channel ?? "Rozmowa"}
      hint={
        c && (
          <>
            {c.product}, {c.email}
            {c.url && (
              <>
                {" "}
                <a
                  href={c.url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-primary underline underline-offset-2"
                >
                  Kanał <ExternalLink className="size-3.5" aria-hidden />
                </a>
              </>
            )}
          </>
        )
      }
      action={
        <Button asChild variant="ghost">
          <Link to="/rozmowy">
            <ArrowLeft /> Wszystkie rozmowy
          </Link>
        </Button>
      }
    >
      {query.isPending && <Loading />}
      {query.isError && <Notice tone="bad">{query.error.message}</Notice>}
      {c && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge row={c} />
            {c.mode !== "live" && (
              <Badge tone={modes[c.mode].tone}>{modes[c.mode].badge}</Badge>
            )}
            <span className="flex-1" />
            {c.status !== "closed" && (
              <>
                <Confirm
                  title="Zakończyć rozmowę?"
                  action="Zakończ"
                  onConfirm={() =>
                    api.post(`${path}/close`).then(() => query.refetch())
                  }
                  trigger={
                    <Button variant="outline" size="sm">
                      Zakończ rozmowę
                    </Button>
                  }
                >
                  Wiadomości, które jeszcze nie wyszły, zostaną anulowane.
                </Confirm>
                <Confirm
                  title="Nie pisać więcej do tego twórcy?"
                  action="Zablokuj adres"
                  destructive
                  onConfirm={() =>
                    api.post(`${path}/block`).then(() => query.refetch())
                  }
                  trigger={
                    <Button variant="ghost" size="sm">
                      Zablokuj adres
                    </Button>
                  }
                >
                  {c.mode === "test"
                    ? "To rozmowa testowa, więc tylko się zakończy. Adres nie trafi na listę zablokowanych."
                    : "Rozmowa się skończy, a adres nie dostanie już oferty żadnego produktu."}
                </Confirm>
              </>
            )}
          </div>
          {c.need && <Notice>{c.need}</Notice>}
          <ol className="grid gap-5">
            {c.messages.map((message) => (
              <MessageItem
                key={message.id}
                message={message}
                path={path}
                closed={c.status === "closed"}
              />
            ))}
          </ol>
          <Decision conversation={c} path={path} />
          <Simulation conversation={c} path={path} />
        </>
      )}
    </Page>
  );
}

const kinds: Record<Message["kind"], string> = {
  offer: "Oferta",
  reminder: "Ponowienie",
  answer: "Odpowiedź",
  manual: "Twoja wiadomość",
  reply: "Odpowiedź twórcy",
  auto: "Automatyczna odpowiedź",
  bounce: "Zwrot z serwera poczty",
};
const states: Partial<Record<Message["state"], { label: string; tone: Tone }>> =
  {
    draft: { label: "Szkic", tone: "warn" },
    queued: { label: "W kolejce", tone: "neutral" },
    sending: { label: "Wysyłanie", tone: "neutral" },
    uncertain: { label: "Nie wiadomo, czy wyszła", tone: "bad" },
    failed: { label: "Nie wysłano", tone: "bad" },
  };

function MessageItem({
  message: m,
  path,
  closed,
}: {
  message: Message;
  path: string;
  closed: boolean;
}) {
  const act = useMutation({
    mutationFn: ({ action, body }: { action: string; body?: unknown }) =>
      api.post(`${path}/messages/${m.id}/${action}`, body),
  });
  const state = states[m.state];
  return (
    <li
      className={cn(
        "grid w-full max-w-2xl gap-2",
        m.direction === "out" && "justify-self-end",
      )}
    >
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-muted-foreground">
        <span className="font-medium text-foreground">
          {kinds[m.kind]}
          {m.offer && `: ${m.offer}`}
        </span>
        {m.at && <span>{formatDateTime(m.at)}</span>}
        {state && <Badge tone={state.tone}>{state.label}</Badge>}
      </div>
      {m.state === "draft" ? (
        <Draft message={m} path={path} />
      ) : (
        <MailText subject={m.subject} text={m.body} />
      )}
      <ReplyNotes message={m} />
      {m.error && m.state !== "uncertain" && (
        <p className="text-[13px] text-destructive">{m.error}</p>
      )}
      {!closed && m.state === "uncertain" && (
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            disabled={act.isPending}
            onClick={() =>
              act.mutate({ action: "resolve", body: { sent: true } })
            }
          >
            Jest w Wysłanych
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={act.isPending}
            onClick={() =>
              act.mutate({ action: "resolve", body: { sent: false } })
            }
          >
            Nie ma jej, wyślij ponownie
          </Button>
        </div>
      )}
      {!closed && m.state === "failed" && (
        <div>
          <Button
            size="sm"
            variant="outline"
            busy={act.isPending}
            onClick={() => act.mutate({ action: "retry" })}
          >
            Wyślij ponownie
          </Button>
        </div>
      )}
    </li>
  );
}
