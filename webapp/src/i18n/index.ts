import i18n from "i18next";
import { initReactI18next } from "react-i18next";

import { setApiLanguage } from "@/lib/api";
import { telegramLanguage } from "@/lib/telegram";
import type { Lang } from "@/lib/types";

import en from "./locales/en.json";
import ru from "./locales/ru.json";
import uz from "./locales/uz.json";

export const LANGUAGES: { code: Lang; label: string; flag: string }[] = [
  { code: "uz", label: "O'zbekcha", flag: "🇺🇿" },
  { code: "ru", label: "Русский", flag: "🇷🇺" },
  { code: "en", label: "English", flag: "🇬🇧" },
];

export function normalizeLanguage(code: string | undefined | null): Lang {
  const base = (code ?? "").toLowerCase().split(/[-_]/)[0];
  return base === "ru" || base === "en" ? base : "uz";
}

const initial = normalizeLanguage(telegramLanguage());
setApiLanguage(initial);

void i18n.use(initReactI18next).init({
  resources: { uz: { translation: uz }, ru: { translation: ru }, en: { translation: en } },
  lng: initial,
  fallbackLng: "uz",
  interpolation: { escapeValue: false },
  returnNull: false,
});

export function changeLanguage(lang: Lang): void {
  setApiLanguage(lang);
  document.documentElement.lang = lang;
  void i18n.changeLanguage(lang);
}

export default i18n;
