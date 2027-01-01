import { useMutation, useQuery } from "@tanstack/react-query";
import { Pause, Play, Plus, Search as SearchIcon, Square } from "lucide-react";
import { Link, useParams } from "react-router";
import { CreatorList } from "@/components/Creators";
import { Button } from "@/components/ui/button";
import { Confirm } from "@/components/ui/dialog";
import {
  Badge,
  Card,
  CardTitle,
  Empty,
  Loading,
  Notice,
  Page,
  type Tone,
} from "@/components/ui/layout";
import { api } from "@/lib/api";
import type { Search } from "@/lib/types";
import { formatDateTime, formatNumber, plural } from "@/lib/utils";

const states: Record<Search["state"], { label: string; tone: Tone }> = {
  running: { label: "W toku", tone: "good" },
  paused: { label: "Wstrzymane", tone: "warn" },
  done: { label: "Zakończone", tone: "neutral" },
  stopped: { label: "Przerwane", tone: "neutral" },
};

function State({ search }: { search: Search }) {
  if (search.state === "running" && search.note)
    return <Badge tone="warn">Czeka</Badge>;
  return (
    <Badge tone={states[search.state].tone}>{states[search.state].label}</Badge>
  );
}

function Progress({ search }: { search: Search }) {
  return (
    <progress
      aria-label="Sprawdzeni twórcy"
      className="h-1.5 w-full appearance-none overflow-hidden rounded-full [&::-moz-progress-bar]:bg-primary [&::-webkit-progress-bar]:bg-muted [&::-webkit-progress-value]:bg-primary"
      value={search.checked}
      max={search.wanted}
    />
  );
}

export function Searches() {
  const searches = useQuery({
    queryKey: ["searches"],
    queryFn: () => api.get<Search[]>("/searches"),
    refetchInterval: 4000,
  });
  const add = (
    <Button asChild>
      <Link to="/wyszukiwania/nowe">
        <Plus /> Nowe wyszukiwanie
      </Link>
    </Button>
  );
  return (
    <Page
      title="Wyszukiwania"
      hint="Każde szuka twórców dla jednego produktu i ocenia ich według jego wymagań."
      action={searches.data?.length ? add : undefined}
    >
      {searches.isPending && <Loading />}
      {searches.isError && <Notice tone="bad">{searches.error.message}</Notice>}
      {searches.data?.length === 0 && (
        <Empty icon={SearchIcon} title="Nie ma jeszcze wyszukiwań" action={add}>
          Wybierz produkt i frazy, a aplikacja znajdzie twórców i sprawdzi, czy
          spełniają wymagania.
        </Empty>
      )}
      <div className="grid gap-3">
        {searches.data?.map((search) => (
          <Link
            key={search.id}
            to={`/wyszukiwania/${search.id}`}
            className="group rounded-xl outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
          >
            <Card className="grid gap-2 transition-colors group-hover:border-ring/60">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-semibold break-words">
                  {search.name}
                </h2>
                <State search={search} />
              </div>
              <p className="text-muted-foreground">
                {search.product}, {formatDateTime(search.created)}
              </p>
              {search.state !== "done" && <Progress search={search} />}
              <p className="text-[13px] text-muted-foreground">
                Sprawdzono {formatNumber(search.checked)} z{" "}
                {formatNumber(search.wanted)}, pasuje{" "}
                {plural(search.matched, "twórca", "twórców", "twórców")}
              </p>
            </Card>
          </Link>
        ))}
      </div>
    </Page>
  );
}

export function SearchPage() {
  const { id } = useParams();
  const query = useQuery({
    queryKey: ["searches", id],
    queryFn: () => api.get<Search>(`/searches/${id}`),
    refetchInterval: 3000,
  });
  const act = useMutation({
    mutationFn: (action: "pause" | "resume" | "stop") =>
      api.post(`/searches/${id}/${action}`),
  });
  const search = query.data;
  if (!search)
    return (
      <Page title="Wyszukiwanie">
        {query.isError ? (
          <Notice tone="bad">{query.error.message}</Notice>
        ) : (
          <Loading />
        )}
      </Page>
    );
  const open = search.state === "running" || search.state === "paused";
  const facts = [
    ["Znalezione kanały", search.found],
    ["Sprawdzeni nowi", search.checked],
    ["Znani wcześniej", search.known],
    ["W trakcie oceny", search.waiting],
    ["Pasują", search.matched],
  ] as const;
  return (
    <Page
      title={search.name}
      hint={
        <>
          <Link
            to={`/produkty/${search.product_id}`}
            className="underline underline-offset-2"
          >
            {search.product}
          </Link>
          , {formatDateTime(search.created)}
        </>
      }
      action={
        open && (
          <div className="flex gap-2">
            {search.state === "running" ? (
              <Button
                variant="outline"
                busy={act.isPending}
                onClick={() => act.mutate("pause")}
              >
                <Pause /> Wstrzymaj
              </Button>
            ) : (
              <Button busy={act.isPending} onClick={() => act.mutate("resume")}>
                <Play /> Wznów
              </Button>
            )}
            <Confirm
              title="Zakończyć wyszukiwanie?"
              action="Zakończ"
              onConfirm={() => act.mutateAsync("stop")}
              trigger={
                <Button variant="outline">
                  <Square /> Zakończ
                </Button>
              }
            >
              Znalezieni już twórcy zostaną. Nowi nie będą szukani.
            </Confirm>
          </div>
        )
      }
    >
      {search.state === "running" && search.note && (
        <Notice
          action={
            <Button
              variant="outline"
              size="sm"
              onClick={() => act.mutate("resume")}
            >
              Spróbuj teraz
            </Button>
          }
        >
          {search.note} Wyszukiwanie ruszy samo.
        </Notice>
      )}
      <Card className="grid gap-4">
        <div className="flex items-center gap-4">
          <State search={search} />
          <Progress search={search} />
          <span className="whitespace-nowrap tabular-nums">
            {formatNumber(search.checked)} z {formatNumber(search.wanted)}
          </span>
        </div>
        <dl className="grid grid-cols-2 gap-4 sm:grid-cols-5">
          {facts.map(([label, value]) => (
            <div key={label}>
              <dt className="text-[13px] text-muted-foreground">{label}</dt>
              <dd className="text-xl font-semibold tabular-nums">
                {formatNumber(value)}
              </dd>
            </div>
          ))}
        </dl>
        {search.state === "done" && search.checked < search.wanted && (
          <p className="text-muted-foreground">
            Frazy nie dały więcej nowych kanałów. Dodaj inne frazy w nowym
            wyszukiwaniu.
          </p>
        )}
      </Card>
      <CreatorList search={search.id} />
      <Card>
        <CardTitle>Frazy</CardTitle>
        <ul className="grid gap-1.5">
          {search.queries?.map((q, index) => (
            <li key={index} className="flex justify-between gap-4">
              <span className="min-w-0 break-words">
                {q.phrase}{" "}
                <span className="text-muted-foreground">
                  ({q.source === "video" ? "filmy" : "kanały"})
                </span>
              </span>
              <span className="shrink-0 text-muted-foreground">
                {q.pages === 0
                  ? "czeka"
                  : plural(q.found, "kanał", "kanały", "kanałów")}
              </span>
            </li>
          ))}
        </ul>
      </Card>
    </Page>
  );
}
