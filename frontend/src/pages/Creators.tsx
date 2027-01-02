import { useSearchParams } from "react-router";
import { CreatorList } from "@/components/Creators";
import { Select } from "@/components/ui/form";
import { Page } from "@/components/ui/layout";
import { useProducts } from "./Products";

export function Creators() {
  const products = useProducts();
  const [params, setParams] = useSearchParams();
  const product = params.get("produkt") ?? "";
  return (
    <Page
      title="Twórcy"
      hint="Ocena każdego twórcy dla produktu, z powodami i adresami."
      action={
        (products.data?.length ?? 0) > 1 && (
          <Select
            aria-label="Produkt"
            className="w-60"
            value={product || "all"}
            onChange={(value) =>
              setParams(value === "all" ? {} : { produkt: value }, {
                replace: true,
              })
            }
            options={[
              { value: "all", label: "Wszystkie produkty" },
              ...products.data!.map((p) => ({
                value: String(p.id),
                label: p.name,
              })),
            ]}
          />
        )
      }
    >
      <CreatorList key={product} product={Number(product) || undefined} />
    </Page>
  );
}
