import { useTranslation } from "react-i18next";

import { amount, date, dateTime, durationParts, money } from "@/lib/format";
import type { Lang } from "@/lib/types";

export function useFormat() {
  const { t, i18n } = useTranslation();
  const lang = (i18n.resolvedLanguage ?? "uz") as Lang;
  return {
    lang,
    money: (tiyin: number) => money(tiyin, t("currency")),
    amount,
    date: (iso: string) => date(iso, lang),
    dateTime: (iso: string) => dateTime(iso, lang),
    duration: (days: number) => {
      const { n, unit } = durationParts(days);
      return t(`duration.${unit}`, { count: n });
    },
  };
}
