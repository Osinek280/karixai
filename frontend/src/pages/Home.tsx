import { useMutation, useQuery } from "@tanstack/react-query";
import { CircleCheck, Circle } from "lucide-react";
import { Link } from "react-router";
import { Notices, Waiting } from "@/components/Replies";
import { useStatus } from "@/components/Shell";
import { Button } from "@/components/ui/button";
import { Card, CardTitle, Notice, Page } from "@/components/ui/layout";
import { api } from "@/lib/api";
import type { Search } from "@/lib/types";
import { useProducts } from "./Products";
import { useSettings } from "./Settings";

export function Home() {
  const status = useStatus();
  const settings = useSettings();
  const products = useProducts();
  const searches = useQuery({
    queryKey: ["searches"],
    queryFn: () => api.get<Search[]>("/searches"),
  });
  const retry = useMutation({
    mutationFn: (id: number) => api.post(`/tasks/${id}/retry`),
  });
  const s = settings.data;
  const steps = [
    { done: !!s?.openai, text: "Dodaj klucz OpenAI", to: "/ustawienia" },
    { done: !!s?.youtube, text: "Dodaj klucz YouTube", to: "/ustawienia" },
    { done: !!s?.mail, text: "Podłącz skrzynkę", to: "/ustawienia" },
    { done: !!s?.footer.trim(), text: "Napisz stopkę", to: "/ustawienia" },
    {
      done: !!products.data?.some((p) => p.missing.length === 0),
      text: "Dodaj produkt z wymaganiami i ofertami",
      to: products.data?.length ? "/produkty" : "/produkty/nowy",
    },
    {
      done: !!searches.data?.length,
      text: "Uruchom pierwsze wyszukiwanie",
      to: "/wyszukiwania/nowe",
    },
  ];
  const loaded = s && products.data && searches.data;
  return (
    <Page
      title="Start"
      hint="Wyszukiwanie twórców i kontakt z nimi w jednym miejscu."
    >
      <Notices />
      <Waiting />
      {status.data?.failed.map((task) => (
        <Notice
          key={task.id}
          tone="bad"
          action={
            <Button
              variant="outline"
              size="sm"
              busy={retry.isPending}
              onClick={() => retry.mutate(task.id)}
            >
              Ponów
            </Button>
          }
        >
          Zadanie w tle nie powiodło się: {task.error ?? task.kind}
        </Notice>
      ))}
      {loaded && steps.some((step) => !step.done) && (
        <Card>
          <CardTitle>Pierwsze kroki</CardTitle>
          <ol className="grid gap-1">
            {steps.map((step) => (
              <li key={step.text}>
                <Link
                  to={step.to}
                  className="flex items-center gap-3 rounded-md px-2 py-2 outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50"
                >
                  {step.done ? (
                    <CircleCheck className="size-5 text-primary" />
                  ) : (
                    <Circle className="size-5 text-muted-foreground" />
                  )}
                  <span
                    className={step.done ? "text-muted-foreground" : undefined}
                  >
                    {step.text}
                    {step.done && <span className="sr-only"> (zrobione)</span>}
                  </span>
                </Link>
              </li>
            ))}
          </ol>
        </Card>
      )}
    </Page>
  );
}
