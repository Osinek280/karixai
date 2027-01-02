import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Plus, Sparkles, Trash2, X } from "lucide-react";
import { useDeferredValue, useEffect, useRef, useState } from "react";
import { Link, useBlocker, useNavigate, useParams } from "react-router";
import { toast } from "sonner";
import { MailText } from "@/components/MailText";
import { Button } from "@/components/ui/button";
import { Confirm, Dialog } from "@/components/ui/dialog";
import { Field, Input, Select, Switch, Textarea } from "@/components/ui/form";
import { Card, CardTitle, Loading, Notice, Page } from "@/components/ui/layout";
import { api, type ApiError } from "@/lib/api";
import { kinds, languageName, languages } from "@/lib/criteria";
import type { Criterion, CriterionKind, Product } from "@/lib/types";

type Row<T> = T & { key: string };
type Form = {
  name: string;
  platform: string;
  description: string;
  url: string;
  trailer: string;
  subject: string;
  criteria: Row<Criterion>[];
  offers: Row<{ id: number | null; name: string; body: string }>[];
};

const key = () => Math.random().toString(36).slice(2);
const criterion = (kind: CriterionKind): Row<Criterion> => ({
  key: key(),
  kind,
  required: true,
  text: "",
  languages: [],
  days: kind === "activity" ? 30 : null,
  minimum: null,
  maximum: null,
});

function toForm(product?: Product): Form {
  if (!product)
    return {
      name: "",
      platform: "",
      description: "",
      url: "",
      trailer: "",
      subject: "{produkt}: propozycja współpracy dla {kanał}",
      criteria: [],
      offers: [],
    };
  const { name, platform, description, url, trailer, subject } = product;
  return {
    name,
    platform,
    description,
    url,
    trailer,
    subject,
    criteria: product.criteria.map(
      ({ kind, required, text, languages, days, minimum, maximum }) => ({
        key: key(),
        kind,
        required,
        text,
        languages,
        days,
        minimum,
        maximum,
      }),
    ),
    offers: product.offers.map(({ id, name, body }) => ({
      key: String(id),
      id,
      name,
      body,
    })),
  };
}

const withoutKeys = (form: Form) => ({
  ...form,
  criteria: form.criteria.map(({ key: _, ...rest }) => rest),
  offers: form.offers.map(({ key: _, ...rest }) => rest),
});

export function ProductPage() {
  const { id } = useParams();
  const product = useQuery({
    queryKey: ["products", id],
    queryFn: () => api.get<Product>(`/products/${id}`),
    enabled: !!id,
  });
  if (id && product.isPending)
    return (
      <Page title="Produkt">
        <Loading />
      </Page>
    );
  if (id && product.isError)
    return (
      <Page title="Produkt">
        <Notice tone="bad">{product.error.message}</Notice>
      </Page>
    );
  return <Editor key={id ?? "new"} product={product.data} />;
}

function Editor({ product }: { product?: Product }) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [form, setForm] = useState(() => toForm(product));
  const [saved, setSaved] = useState(() => JSON.stringify(withoutKeys(form)));
  const dirty = JSON.stringify(withoutKeys(form)) !== saved;
  const leaving = useRef(false);
  const tag = useRef(product?.tag ?? "");
  const set = (changes: Partial<Form>) =>
    setForm((old) => ({ ...old, ...changes }));

  const blocker = useBlocker(() => dirty && !leaving.current);
  useEffect(() => {
    if (!dirty) return;
    const ask = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", ask);
    return () => window.removeEventListener("beforeunload", ask);
  }, [dirty]);

  const save = useMutation({
    mutationFn: () =>
      product
        ? api.put<Product>(`/products/${product.id}`, {
            ...withoutKeys(form),
            tag: tag.current,
          })
        : api.post<Product>("/products", withoutKeys(form)),
    onSuccess: (result) => {
      toast.success("Zapisano produkt");
      client.setQueryData(["products", String(result.id)], result);
      tag.current = result.tag;
      if (product) {
        const fresh = toForm(result);
        setForm(fresh);
        setSaved(JSON.stringify(withoutKeys(fresh)));
      } else {
        leaving.current = true;
        navigate(`/produkty/${result.id}`, { replace: true });
      }
    },
  });
  const fields = (save.error as ApiError | null)?.fields ?? {};
  const suggest = useMutation({
    mutationFn: () => {
      const { name, platform, description, url, trailer } = form;
      return api.post<Criterion[]>("/products/suggest", {
        name,
        platform,
        description,
        url,
        trailer,
      });
    },
    onSuccess: (criteria) => {
      // Only the kinds that are not there yet, so nothing typed by hand is lost.
      const has = new Set(form.criteria.map((c) => c.kind));
      const added = criteria.filter((c) => !has.has(c.kind));
      set({
        criteria: [
          ...form.criteria,
          ...added.map((c) => ({ ...c, key: key() })),
        ],
      });
      toast.success(
        added.length
          ? "Dodano propozycje. Sprawdź je i popraw."
          : "AI nie ma nowych propozycji.",
      );
    },
  });

  const text = (
    name: "name" | "platform" | "url" | "trailer",
    label: string,
    placeholder: string,
    optional = true,
  ) => (
    <Field label={label} optional={optional} error={fields[name]}>
      {(field) => (
        <Input
          {...field}
          value={form[name]}
          placeholder={placeholder}
          onChange={(event) => set({ [name]: event.target.value })}
        />
      )}
    </Field>
  );

  return (
    <Page
      wide
      title={product?.name ?? "Nowy produkt"}
      action={
        <div className="flex flex-wrap gap-2">
          {product && (
            <Confirm
              title="Usunąć produkt?"
              action="Usuń produkt"
              destructive
              onConfirm={async () => {
                await api.delete(`/products/${product.id}`);
                leaving.current = true;
                await client.invalidateQueries({
                  queryKey: ["products"],
                  exact: true,
                });
                navigate("/produkty");
              }}
              trigger={
                <Button variant="outline">
                  <Trash2 /> Usuń
                </Button>
              }
            >
              Rozmowy o tym produkcie zostaną zakończone, a zaplanowane
              wiadomości anulowane. Historia wysłanych maili zostanie.
            </Confirm>
          )}
          <Button
            busy={save.isPending}
            disabled={!dirty}
            onClick={() => save.mutate()}
          >
            {product ? "Zapisz zmiany" : "Zapisz produkt"}
          </Button>
        </div>
      }
    >
      {product && product.missing.length > 0 && !dirty && (
        <Notice>
          Przed wyszukiwaniem uzupełnij: {product.missing.join(", ")}.
        </Notice>
      )}
      <div
        // Nothing typed while saving may be lost.
        inert={save.isPending}
        className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_26rem]"
      >
        <div className="grid min-w-0 gap-6">
          <Card>
            <CardTitle>Produkt</CardTitle>
            <div className="grid gap-4 sm:grid-cols-2">
              {text("name", "Nazwa", "np. nazwa gry lub aplikacji", false)}
              {text("platform", "Platforma", "np. Steam, Android")}
              <Field
                label="Krótki opis"
                hint="AI korzysta z niego przy wymaganiach, frazach i ocenie twórców. W mailu wstawi go pole {opis}."
                error={fields.description}
                className="sm:col-span-2"
              >
                {(field) => (
                  <Textarea
                    {...field}
                    value={form.description}
                    onChange={(event) =>
                      set({ description: event.target.value })
                    }
                  />
                )}
              </Field>
              {text("url", "Strona produktu", "https://")}
              {text("trailer", "Zwiastun lub prezentacja", "https://")}
            </div>
          </Card>

          <Criteria
            rows={form.criteria}
            change={(criteria) => set({ criteria })}
            fields={fields}
            suggest={
              <Button
                variant="outline"
                size="sm"
                busy={suggest.isPending}
                disabled={!form.description.trim()}
                title={
                  form.description.trim() ? undefined : "Najpierw opisz produkt"
                }
                onClick={() => suggest.mutate()}
              >
                <Sparkles /> Zaproponuj z AI
              </Button>
            }
          />

          <Offers
            subject={form.subject}
            rows={form.offers}
            change={set}
            fields={fields}
          />
        </div>
        <Preview form={form} />
      </div>
      <Dialog
        open={blocker.state === "blocked"}
        onOpenChange={(open) => !open && blocker.reset?.()}
        title="Masz niezapisane zmiany"
        hint="Po wyjściu z tej strony przepadną."
      >
        <div className="flex justify-end gap-2">
          <Button variant="outline" onClick={() => blocker.reset?.()}>
            Zostań
          </Button>
          <Button variant="destructive" onClick={() => blocker.proceed?.()}>
            Wyjdź bez zapisu
          </Button>
        </div>
      </Dialog>
    </Page>
  );
}

function Criteria({
  rows,
  change,
  fields,
  suggest,
}: {
  rows: Row<Criterion>[];
  change: (rows: Row<Criterion>[]) => void;
  fields: Record<string, string>;
  suggest: React.ReactNode;
}) {
  const edit = (index: number, changes: Partial<Criterion>) =>
    change(rows.map((row, i) => (i === index ? { ...row, ...changes } : row)));
  const single = (kind: CriterionKind) =>
    ["language", "activity", "subscribers"].includes(kind) &&
    rows.some((row) => row.kind === kind);
  return (
    <Card>
      <CardTitle
        hint="Obowiązkowe decydują, czy twórca dostanie maila. Dodatkowe wpływają tylko na kolejność."
        action={suggest}
      >
        Wymagania wobec twórców
      </CardTitle>
      <div className="grid gap-3">
        {rows.map((row, index) => {
          const error = Object.entries(fields).find(
            ([name]) =>
              name === `criteria.${index}` ||
              name.startsWith(`criteria.${index}.`),
          )?.[1];
          return (
            <div key={row.key} className="rounded-lg border p-3">
              <div className="flex items-center justify-between gap-3">
                <span className="font-medium">{kinds[row.kind].label}</span>
                <div className="flex items-center gap-1">
                  <Switch
                    label="Obowiązkowe"
                    checked={row.required}
                    onChange={(required) => edit(index, { required })}
                  />
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Usuń wymaganie: ${kinds[row.kind].label}`}
                    onClick={() => change(rows.filter((_, i) => i !== index))}
                  >
                    <X />
                  </Button>
                </div>
              </div>
              <div className="mt-2">
                <CriterionInput
                  row={row}
                  edit={(changes) => edit(index, changes)}
                />
              </div>
              {error && <p className="mt-1.5 text-destructive">{error}</p>}
            </div>
          );
        })}
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <span className="text-muted-foreground">Dodaj:</span>
        {(Object.keys(kinds) as CriterionKind[])
          .filter((kind) => !single(kind))
          .map((kind) => (
            <Button
              key={kind}
              variant="outline"
              size="sm"
              onClick={() => change([...rows, criterion(kind)])}
            >
              <Plus /> {kinds[kind].label}
            </Button>
          ))}
      </div>
    </Card>
  );
}

const toNumber = (value: string) => {
  const digits = value.replace(/\D/g, "").slice(0, 10);
  return digits ? Number(digits) : null;
};

function CriterionInput({
  row,
  edit,
}: {
  row: Criterion;
  edit: (changes: Partial<Criterion>) => void;
}) {
  const number = (
    name: "days" | "minimum" | "maximum",
    label: string,
    unit: string,
  ) => (
    <label className="flex items-center gap-2">
      {label}
      <Input
        inputMode="numeric"
        className="w-28"
        value={row[name] ?? ""}
        onChange={(event) => edit({ [name]: toNumber(event.target.value) })}
      />
      {unit}
    </label>
  );
  if (row.kind === "language")
    return (
      <div className="flex flex-wrap items-center gap-2">
        {row.languages.map((code) => (
          <span
            key={code}
            className="inline-flex h-8 items-center gap-1 rounded-md bg-accent pr-1 pl-2.5"
          >
            {languageName(code)}
            <button
              type="button"
              aria-label={`Usuń język: ${languageName(code)}`}
              className="rounded p-1 outline-none hover:bg-card focus-visible:ring-2 focus-visible:ring-ring"
              onClick={() =>
                edit({ languages: row.languages.filter((c) => c !== code) })
              }
            >
              <X className="size-3.5" />
            </button>
          </span>
        ))}
        <Select
          aria-label="Dodaj język"
          className="h-8 w-44"
          value=""
          placeholder="Dodaj język"
          onChange={(code) => edit({ languages: [...row.languages, code] })}
          options={languages.filter((l) => !row.languages.includes(l.value))}
        />
      </div>
    );
  if (row.kind === "activity")
    return number("days", "Ostatni film najwyżej", "dni temu");
  if (row.kind === "subscribers")
    return (
      <div className="flex flex-wrap gap-x-5 gap-y-2">
        {number("minimum", "Od", "")}
        {number("maximum", "Do", "")}
      </div>
    );
  return (
    <Textarea
      aria-label={kinds[row.kind].label}
      className="min-h-9"
      value={row.text}
      placeholder={kinds[row.kind].placeholder}
      onChange={(event) => edit({ text: event.target.value })}
    />
  );
}

const variables = [
  "{kanał}",
  "{produkt}",
  "{opis}",
  "{platforma}",
  "{strona}",
  "{zwiastun}",
];

function Offers({
  subject,
  rows,
  change,
  fields,
}: {
  subject: string;
  rows: Form["offers"];
  change: (changes: Partial<Form>) => void;
  fields: Record<string, string>;
}) {
  const edit = (index: number, changes: { name?: string; body?: string }) =>
    change({
      offers: rows.map((row, i) =>
        i === index ? { ...row, ...changes } : row,
      ),
    });
  const move = (index: number, by: number) => {
    const next = [...rows];
    [next[index], next[index + by]] = [next[index + by], next[index]];
    change({ offers: next });
  };
  return (
    <Card>
      <CardTitle hint="Pierwsza oferta wychodzi sama. Następne dopiero po odmowie i Twoim zatwierdzeniu.">
        Oferty
      </CardTitle>
      <div className="grid gap-4">
        <p className="text-[13px] text-muted-foreground">
          W temacie i treści możesz użyć pól:{" "}
          {variables.map((name) => (
            <code
              key={name}
              className="mr-1.5 inline-block rounded bg-muted px-1.5 py-0.5 font-mono text-xs text-foreground"
            >
              {name}
            </code>
          ))}
        </p>
        <Field
          label="Temat maila"
          hint="Jeden dla całej rozmowy. Kolejne wiadomości są odpowiedziami w tym samym wątku."
          error={fields.subject}
        >
          {(field) => (
            <Input
              {...field}
              value={subject}
              onChange={(event) => change({ subject: event.target.value })}
            />
          )}
        </Field>
        {rows.map((row, index) => (
          <div key={row.key} className="grid gap-3 rounded-lg border p-3">
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium">Oferta {index + 1}</span>
              <div className="flex">
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label="Przesuń wyżej"
                  disabled={index === 0}
                  onClick={() => move(index, -1)}
                >
                  <ArrowUp />
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label="Przesuń niżej"
                  disabled={index === rows.length - 1}
                  onClick={() => move(index, 1)}
                >
                  <ArrowDown />
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`Usuń ofertę ${index + 1}`}
                  onClick={() =>
                    change({ offers: rows.filter((_, i) => i !== index) })
                  }
                >
                  <X />
                </Button>
              </div>
            </div>
            <Field label="Nazwa" hint="Widoczna tylko dla Ciebie.">
              {(field) => (
                <Input
                  {...field}
                  value={row.name}
                  placeholder="np. Stawka za film"
                  onChange={(event) =>
                    edit(index, { name: event.target.value })
                  }
                />
              )}
            </Field>
            <Field
              label="Treść wiadomości"
              hint="Stopka z Ustawień doda się sama."
              error={
                fields[`offers.${index}.body`] ?? fields[`offers.${index}`]
              }
            >
              {(field) => (
                <Textarea
                  {...field}
                  className="min-h-36"
                  value={row.body}
                  onChange={(event) =>
                    edit(index, { body: event.target.value })
                  }
                />
              )}
            </Field>
          </div>
        ))}
        <Button
          variant="outline"
          className="w-fit"
          onClick={() =>
            change({
              offers: [...rows, { key: key(), id: null, name: "", body: "" }],
            })
          }
        >
          <Plus /> Dodaj ofertę
        </Button>
      </div>
    </Card>
  );
}

function Preview({ form }: { form: Form }) {
  const { name, platform, description, url, trailer, subject } = form;
  const body = form.offers[0]?.body ?? "";
  const draft = useDeferredValue(
    JSON.stringify({
      name,
      platform,
      description,
      url,
      trailer,
      subject,
      body,
    }),
  );
  const preview = useQuery({
    queryKey: ["preview", draft],
    queryFn: () =>
      api.post<{
        subject: string;
        text: string;
        missing: string[];
        footer: boolean;
      }>("/products/preview", JSON.parse(draft)),
    enabled: !!body.trim(),
    placeholderData: keepPreviousData,
    retry: false,
  });
  const mail = body.trim() ? preview.data : undefined;
  return (
    <Card className="xl:sticky xl:top-8">
      <CardTitle hint="Tak wygląda mail do kanału o nazwie „Przykładowy kanał”.">
        Pierwsza wiadomość
      </CardTitle>
      {!body.trim() && (
        <p className="text-muted-foreground">
          Dodaj treść pierwszej oferty, aby zobaczyć podgląd.
        </p>
      )}
      {mail && (
        <div className="grid gap-3">
          <MailText subject={mail.subject} text={mail.text} />
          {mail.missing.length > 0 && (
            <Notice>
              Brakuje danych: {mail.missing.join(", ")}. Bez nich mail nie
              wyjdzie.
            </Notice>
          )}
          {!mail.footer && (
            <Notice>
              <span>
                Stopka jest pusta.{" "}
                <Link to="/ustawienia" className="underline">
                  Uzupełnij ją w Ustawieniach
                </Link>
                .
              </span>
            </Notice>
          )}
        </div>
      )}
      {preview.isError && (
        <p className="mt-2 text-destructive">
          Podgląd pojawi się po poprawieniu adresów stron.
        </p>
      )}
    </Card>
  );
}
