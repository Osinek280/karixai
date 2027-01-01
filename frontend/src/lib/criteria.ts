import type { Criterion, CriterionKind } from "./types";
import { formatNumber, plural } from "./utils";

export const kinds: Record<
  CriterionKind,
  { label: string; placeholder?: string }
> = {
  topic: {
    label: "Tematyka",
    placeholder: "np. gry o budowaniu i przetrwaniu",
  },
  content: {
    label: "Rodzaj treści",
    placeholder: "np. recenzje i pokazy rozgrywki",
  },
  language: { label: "Język" },
  activity: { label: "Aktywność" },
  subscribers: { label: "Subskrypcje" },
  other: {
    label: "Inne",
    placeholder: "np. twórca pokazuje w filmach małe, niezależne projekty",
  },
};

const names = new Intl.DisplayNames("pl", { type: "language" });
export function languageName(code: string) {
  try {
    return names.of(code) ?? code;
  } catch {
    return code;
  }
}
const codes =
  "pl en de fr es it pt nl cs sk uk ru lt lv et hu ro bg hr sr sl sv no da fi el tr ar he hi id ja ko th vi zh";
export const languages = codes
  .split(" ")
  .map((value) => ({ value, label: languageName(value) }))
  .sort((a, b) => a.label.localeCompare(b.label, "pl"));

export function describe(c: Criterion): string {
  switch (c.kind) {
    case "language":
      return `Język: ${c.languages.map(languageName).join(" lub ")}`;
    case "activity":
      return `Film w ciągu ostatnich ${plural(c.days ?? 0, "dnia", "dni", "dni")}`;
    case "subscribers":
      return [
        "Subskrypcje:",
        c.minimum !== null && `od ${formatNumber(c.minimum)}`,
        c.maximum !== null && `do ${formatNumber(c.maximum)}`,
      ]
        .filter(Boolean)
        .join(" ");
    default:
      return c.text;
  }
}
