import type { Lang } from "./types";

const locales: Record<Lang, string> = { uz: "uz-Latn-UZ", ru: "ru-RU", en: "en-GB" };
const NNBSP = " ";

/** Integer tiyin → "49 000" (no floats anywhere). */
export function amount(tiyin: number): string {
  const sum = Math.trunc(tiyin / 100);
  return String(sum).replace(/\B(?=(\d{3})+(?!\d))/g, NNBSP);
}

export function money(tiyin: number, currency: string): string {
  return `${amount(tiyin)}${NNBSP}${currency}`;
}

export function date(iso: string, lang: Lang): string {
  return new Intl.DateTimeFormat(locales[lang], {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    timeZone: "Asia/Tashkent",
  }).format(new Date(iso));
}

export function dateTime(iso: string, lang: Lang): string {
  return new Intl.DateTimeFormat(locales[lang], {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: "Asia/Tashkent",
  }).format(new Date(iso));
}

export function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

type Unit = "day" | "month" | "year";

/** 30 → 1 month, 180 → 6 months, 365 → 1 year, otherwise days. */
export function durationParts(days: number): { n: number; unit: Unit } {
  if (days >= 360 && days % 365 === 0) return { n: days / 365, unit: "year" };
  if (days >= 28 && days % 30 === 0) return { n: days / 30, unit: "month" };
  return { n: days, unit: "day" };
}
