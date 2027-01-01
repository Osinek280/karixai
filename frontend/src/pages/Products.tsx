import { useQuery } from "@tanstack/react-query";
import { Package, Plus } from "lucide-react";
import { Link } from "react-router";
import { Button } from "@/components/ui/button";
import {
  Badge,
  Card,
  Empty,
  Loading,
  Notice,
  Page,
} from "@/components/ui/layout";
import { api } from "@/lib/api";
import type { Product } from "@/lib/types";
import { plural } from "@/lib/utils";

export function useProducts() {
  return useQuery({
    queryKey: ["products"],
    queryFn: () => api.get<Product[]>("/products"),
  });
}

export function Products() {
  const products = useProducts();
  const add = (
    <Button asChild>
      <Link to="/produkty/nowy">
        <Plus /> Dodaj produkt
      </Link>
    </Button>
  );
  return (
    <Page
      title="Produkty"
      hint="Co promujesz, kogo szukasz i co mu proponujesz."
      action={products.data?.length ? add : undefined}
    >
      {products.isPending && <Loading />}
      {products.isError && <Notice tone="bad">{products.error.message}</Notice>}
      {products.data?.length === 0 && (
        <Empty icon={Package} title="Nie ma jeszcze produktów" action={add}>
          Opisz produkt, wymagania wobec twórców i oferty. Na tej podstawie
          aplikacja znajdzie twórców i do nich napisze.
        </Empty>
      )}
      <div className="grid gap-3">
        {products.data?.map((product) => (
          <Link
            key={product.id}
            to={`/produkty/${product.id}`}
            className="group rounded-xl outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
          >
            <Card className="transition-colors group-hover:border-ring/60">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-semibold break-words">
                  {product.name}
                </h2>
                {product.platform && <Badge>{product.platform}</Badge>}
                {product.missing.length > 0 && (
                  <Badge tone="warn">Do uzupełnienia</Badge>
                )}
              </div>
              {product.description && (
                <p className="mt-1 line-clamp-2 text-muted-foreground">
                  {product.description}
                </p>
              )}
              <p className="mt-2 text-[13px] text-muted-foreground">
                {plural(
                  product.criteria.length,
                  "wymaganie",
                  "wymagania",
                  "wymagań",
                )}
                , {plural(product.offers.length, "oferta", "oferty", "ofert")}
              </p>
            </Card>
          </Link>
        ))}
      </div>
    </Page>
  );
}
