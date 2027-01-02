import { useMutation } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { Button } from "@/components/ui/button";
import { Checkbox, Field, Input, Select, Textarea } from "@/components/ui/form";
import {
  Badge,
  Card,
  CardTitle,
  Loading,
  Notice,
  Page,
} from "@/components/ui/layout";
import { api, type ApiError } from "@/lib/api";
import { describe } from "@/lib/criteria";
import { plural } from "@/lib/utils";
import { useProducts } from "./Products";
import { useSettings } from "./Settings";

export function NewSearch() {
  const navigate = useNavigate();
  const products = useProducts();
  const settings = useSettings();
  const [chosen, setChosen] = useState("");
  const [name, setName] = useState("");
  const [text, setText] = useState("");
  const [wanted, setWanted] = useState("100");
  const [videos, setVideos] = useState(true);
  const [channels, setChannels] = useState(true);
  const ready = products.data?.filter((p) => p.missing.length === 0) ?? [];
  const id =
    chosen || (products.data?.length === 1 ? String(products.data[0].id) : "");
  const product = products.data?.find((p) => String(p.id) === id);
  const phrases = text.split("\n").filter((line) => line.trim());

  const suggest = useMutation({
    mutationFn: () =>
      api.post<string[]>("/searches/suggest", { product_id: Number(id) }),
    onSuccess: (found) =>
      setText((old) => [old.trim(), ...found].filter(Boolean).join("\n")),
  });
  const create = useMutation({
    mutationFn: () =>
      api.post<{ id: number }>("/searches", {
        product_id: Number(id),
        name,
        phrases,
        wanted: Number(wanted) || 0,
        videos,
        channels,
      }),
    onSuccess: (search) => navigate(`/wyszukiwania/${search.id}`),
    meta: { silent: true },
  });
  const error = create.error as ApiError | null;

  if (products.isPending)
    return (
      <Page title="Nowe wyszukiwanie">
        <Loading />
      </Page>
    );
  return (
    <Page
      title="Nowe wyszukiwanie"
      hint="Pasujący twórcy z pewnym adresem trafią do kolejki wiadomości."
    >
      {settings.data && !settings.data.youtube && (
        <Notice
          action={
            <Button asChild variant="outline" size="sm">
              <Link to="/ustawienia">Ustawienia</Link>
            </Button>
          }
        >
          Do wyszukiwania potrzebny jest klucz YouTube.
        </Notice>
      )}
      {settings.data && !settings.data.openai && (
        <Notice>
          Bez klucza OpenAI twórcy będą tylko zbierani. Ocena zaczeka na klucz.
        </Notice>
      )}
      {products.data?.length === 0 ? (
        <Notice
          action={
            <Button asChild variant="outline" size="sm">
              <Link to="/produkty/nowy">Dodaj produkt</Link>
            </Button>
          }
        >
          Wyszukiwanie korzysta z wymagań produktu, więc najpierw dodaj produkt.
        </Notice>
      ) : (
        <form
          className="grid gap-6"
          onSubmit={(event) => {
            event.preventDefault();
            create.mutate();
          }}
        >
          <Card>
            <CardTitle>Produkt</CardTitle>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Dla którego produktu">
                {(field) => (
                  <Select
                    {...field}
                    value={id}
                    placeholder="Wybierz produkt"
                    onChange={setChosen}
                    options={products.data!.map((p) => ({
                      value: String(p.id),
                      label: ready.includes(p)
                        ? p.name
                        : `${p.name} (niepełny)`,
                    }))}
                  />
                )}
              </Field>
              <Field label="Nazwa wyszukiwania" optional>
                {(field) => (
                  <Input
                    {...field}
                    value={name}
                    placeholder={phrases[0] ?? "np. Polskie kanały, styczeń"}
                    onChange={(event) => setName(event.target.value)}
                  />
                )}
              </Field>
            </div>
            {product && product.missing.length > 0 && (
              <Notice
                className="mt-4"
                action={
                  <Button asChild variant="outline" size="sm">
                    <Link to={`/produkty/${product.id}`}>Uzupełnij</Link>
                  </Button>
                }
              >
                Brakuje: {product.missing.join(", ")}.
              </Notice>
            )}
            {product && product.criteria.length > 0 && (
              <ul className="mt-4 flex flex-wrap gap-2">
                {product.criteria.map((c, index) => (
                  <li key={index} className="max-w-full">
                    <Badge
                      tone={c.required ? "good" : "neutral"}
                      className="max-w-full whitespace-normal"
                    >
                      {describe(c)}
                    </Badge>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card>
            <CardTitle
              hint="Jedna fraza w wierszu. Takie, jakie wpisałby widz w wyszukiwarce YouTube."
              action={
                <Button
                  variant="outline"
                  size="sm"
                  busy={suggest.isPending}
                  disabled={!product}
                  onClick={() => suggest.mutate()}
                >
                  <Sparkles /> Zaproponuj z AI
                </Button>
              }
            >
              Frazy
            </CardTitle>
            <Textarea
              aria-label="Frazy"
              className="min-h-36"
              value={text}
              aria-invalid={error?.fields.phrases ? true : undefined}
              onChange={(event) => setText(event.target.value)}
            />
            <div className="mt-4 grid gap-4 sm:grid-cols-2">
              <div className="grid content-start gap-2.5">
                <span className="font-medium">Gdzie szukać</span>
                <Checkbox
                  checked={videos}
                  onChange={setVideos}
                  hint="Znajduje twórców, którzy niedawno o tym nagrali."
                >
                  Filmy
                </Checkbox>
                <Checkbox
                  checked={channels}
                  onChange={setChannels}
                  hint="Znajduje kanały, które mają to w nazwie lub opisie."
                >
                  Kanały
                </Checkbox>
              </div>
              <Field
                label="Ilu nowych twórców sprawdzić"
                hint="Nie liczą się twórcy ocenieni już dla tego produktu."
                error={error?.fields.wanted && "Wpisz liczbę od 1 do 5000."}
              >
                {(field) => (
                  <Input
                    {...field}
                    inputMode="numeric"
                    className="max-w-32"
                    value={wanted}
                    onChange={(event) =>
                      setWanted(event.target.value.replace(/\D/g, ""))
                    }
                  />
                )}
              </Field>
            </div>
          </Card>
          {error && <Notice tone="bad">{error.message}</Notice>}
          <div className="flex flex-wrap items-center gap-3">
            <Button
              type="submit"
              busy={create.isPending}
              disabled={!product || !phrases.length || (!videos && !channels)}
            >
              Szukaj twórców
            </Button>
            <span className="text-muted-foreground">
              {!videos && !channels
                ? "Zaznacz filmy, kanały albo jedno i drugie."
                : phrases.length > 0 &&
                  `Zużyje co najmniej ${plural(phrases.length * (Number(videos) + Number(channels)), "zapytanie", "zapytania", "zapytań")} ze 100 dostępnych dziennie.`}
            </span>
          </div>
        </form>
      )}
    </Page>
  );
}
