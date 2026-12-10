import { useRouter, useRouterState } from "@tanstack/react-router";
import { useEffect } from "react";

import { tg } from "@/lib/telegram";

const ROOTS = new Set(["/", "/catalog", "/orders", "/profile", "/admin"]);

/** Telegram's native back button mirrors in-app navigation on every non-root screen. */
export function useTelegramBackButton() {
  const router = useRouter();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  useEffect(() => {
    const button = tg?.BackButton;
    if (!button) return;
    const onBack = () => {
      if (window.history.length > 1) router.history.back();
      else void router.navigate({ to: pathname.startsWith("/admin/") ? "/admin" : "/" });
    };
    if (ROOTS.has(pathname)) button.hide();
    else button.show();
    button.onClick(onBack);
    return () => button.offClick(onBack);
  }, [pathname, router]);
}
