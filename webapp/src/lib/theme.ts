/** Theme mode (System / Light / Dark), remembered per Telegram user. */

import { useSyncExternalStore } from "react";

import { tg } from "./telegram";

export type ThemeMode = "system" | "light" | "dark";
export type Theme = "light" | "dark";

const KEY = "theme_mode";
let mode: ThemeMode = "system";
const listeners = new Set<() => void>();

interface CloudStorage {
  getItem(key: string, cb: (err: string | null, value?: string) => void): void;
  setItem(key: string, value: string, cb?: (err: string | null) => void): void;
}

function cloud(): CloudStorage | undefined {
  const app = tg as unknown as {
    CloudStorage?: CloudStorage;
    isVersionAtLeast?: (v: string) => boolean;
  };
  return app.isVersionAtLeast?.("6.9") ? app.CloudStorage : undefined;
}

function systemTheme(): Theme {
  if (tg?.colorScheme) return tg.colorScheme;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function resolvedTheme(): Theme {
  return mode === "system" ? systemTheme() : mode;
}

function apply(): void {
  const theme = resolvedTheme();
  document.documentElement.dataset.theme = theme;
  const bg = getComputedStyle(document.documentElement).getPropertyValue("--bg").trim();
  try {
    tg?.setHeaderColor?.(bg);
    tg?.setBackgroundColor?.(bg);
    tg?.setBottomBarColor?.(bg);
  } catch {
    /* older clients */
  }
  for (const listener of listeners) listener();
}

function isMode(value: unknown): value is ThemeMode {
  return value === "system" || value === "light" || value === "dark";
}

export function initTheme(): void {
  const local = localStorage.getItem(KEY);
  if (isMode(local)) mode = local;
  apply();
  cloud()?.getItem(KEY, (err, value) => {
    if (!err && isMode(value) && value !== mode) {
      mode = value;
      localStorage.setItem(KEY, value);
      apply();
    }
  });
  tg?.onEvent("themeChanged", () => {
    if (mode === "system") apply();
  });
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    if (mode === "system") apply();
  });
}

export function setThemeMode(next: ThemeMode): void {
  mode = next;
  localStorage.setItem(KEY, next);
  cloud()?.setItem(KEY, next);
  apply();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useTheme(): { mode: ThemeMode; theme: Theme } {
  const current = useSyncExternalStore(subscribe, () => `${mode}:${resolvedTheme()}`);
  const [m, t] = current.split(":") as [ThemeMode, Theme];
  return { mode: m, theme: t };
}
