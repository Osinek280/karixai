import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

const date = new Intl.DateTimeFormat("pl", { dateStyle: "medium" });
const dateTime = new Intl.DateTimeFormat("pl", {
  dateStyle: "medium",
  timeStyle: "short",
});
const number = new Intl.NumberFormat("pl");

export const formatDate = (value: string) => date.format(new Date(value));
export const formatDateTime = (value: string) =>
  dateTime.format(new Date(value));
export const formatNumber = (value: number) => number.format(value);

/** Polish plural: 1 twórca, 2 twórców, 5 twórców. */
export function plural(n: number, one: string, few: string, many: string) {
  const form =
    n === 1
      ? one
      : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14)
        ? few
        : many;
  return `${formatNumber(n)} ${form}`;
}
