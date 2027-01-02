import { SearchX } from "lucide-react";
import { Link } from "react-router";
import { Button } from "@/components/ui/button";
import { Empty, Page } from "@/components/ui/layout";

export function Missing() {
  return (
    <Page title="Nie ma takiej strony">
      <Empty
        icon={SearchX}
        title="Adres jest nieaktualny"
        action={
          <Button asChild>
            <Link to="/">Przejdź na start</Link>
          </Button>
        }
      />
    </Page>
  );
}
