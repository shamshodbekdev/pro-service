import "./index.css";
import "./i18n";

import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { StrictMode, useEffect } from "react";
import { createRoot } from "react-dom/client";

import { AppGate } from "@/components/Gate";
import { ToastProvider } from "@/components/toast";
import { keys } from "@/hooks/queries";
import { changeLanguage, normalizeLanguage } from "@/i18n";
import { api, ApiError } from "@/lib/api";
import { boot, startParam } from "@/lib/telegram";
import { initTheme } from "@/lib/theme";

import { router } from "./router";

boot();
initTheme();

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      retry: (count, error) =>
        !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 2,
    },
  },
});

function LanguageSync() {
  const me = useQuery({ queryKey: keys.me, queryFn: api.me, staleTime: 60_000 });
  useEffect(() => {
    if (me.data?.language_selected) changeLanguage(normalizeLanguage(me.data.language));
  }, [me.data?.language, me.data?.language_selected]);
  return null;
}

function DeepLink() {
  useEffect(() => {
    const param = startParam();
    if (!param) return;
    const [kind, ...rest] = param.split("_");
    const value = rest.join("_");
    const routes: Record<string, string> = {
      product: `/product/${value}`,
      order: `/order/${value}`,
      pay: `/pay/${value}`,
    };
    const target =
      routes[kind ?? ""] ??
      (["orders", "referral", "support", "subscriptions"].includes(param) ? `/${param}` : null);
    if (target && /^[\w/-]+$/.test(target)) void router.navigate({ to: target, replace: true });
  }, []);
  return null;
}

const root = document.getElementById("root");
if (root)
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <LanguageSync />
          <AppGate>
            <DeepLink />
            <RouterProvider router={router} />
          </AppGate>
        </ToastProvider>
      </QueryClientProvider>
    </StrictMode>,
  );
