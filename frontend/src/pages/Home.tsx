import { useStatus } from "@/components/Shell";
import { Card, CardTitle, Page } from "@/components/ui/layout";

export function Home() {
  const status = useStatus();
  return (
    <Page
      title="Start"
      hint="Wyszukiwanie twórców i kontakt z nimi w jednym miejscu."
    >
      <Card>
        <CardTitle>Stan aplikacji</CardTitle>
        <p>
          {status.data?.worker
            ? "Wszystko działa. Praca w tle jest włączona."
            : "Sprawdzam, czy praca w tle jest włączona."}
        </p>
      </Card>
    </Page>
  );
}
