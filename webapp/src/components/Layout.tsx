import { Link, Outlet, useRouterState } from "@tanstack/react-router";
import clsx from "clsx";
import { useTranslation } from "react-i18next";

import { useTelegramBackButton } from "@/hooks/useBackButton";
import { haptic } from "@/lib/telegram";

const TABS = [
  { to: "/", key: "home", icon: "🏠" },
  { to: "/orders", key: "orders", icon: "🧾" },
  { to: "/subscriptions", key: "subscriptions", icon: "💎" },
  { to: "/profile", key: "profile", icon: "👤" },
] as const;

const TAB_PATHS = new Set<string>(TABS.map((t) => t.to));

export function Layout() {
  useTelegramBackButton();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const showTabs = TAB_PATHS.has(pathname);
  return (
    <div className="mx-auto min-h-screen max-w-xl">
      <main className={clsx("px-4 pt-[calc(var(--safe-top)+1rem)]", showTabs ? "pb-28" : "pb-8")}>
        <Outlet />
      </main>
      {showTabs && <TabBar pathname={pathname} />}
    </div>
  );
}

function TabBar({ pathname }: { pathname: string }) {
  const { t } = useTranslation();
  return (
    <nav className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-bg/85 pb-safe backdrop-blur-xl">
      <div className="mx-auto grid max-w-xl grid-cols-4 px-2 pt-2">
        {TABS.map((tab) => {
          const active = pathname === tab.to;
          return (
            <Link
              key={tab.to}
              to={tab.to}
              onClick={() => haptic.select()}
              className="flex flex-col items-center gap-0.5 py-1"
            >
              <span
                className={clsx(
                  "grid h-8 w-14 place-items-center rounded-full text-lg transition",
                  active ? "bg-accent/20" : "grayscale-[0.6] opacity-70",
                )}
              >
                {tab.icon}
              </span>
              <span
                className={clsx("text-[11px] font-medium", active ? "text-text" : "text-muted")}
              >
                {t(`nav.${tab.key}`)}
              </span>
            </Link>
          );
        })}
      </div>
    </nav>
  );
}

export function PageHeader({ title, subtitle }: { title: string; subtitle?: string }) {
  return (
    <header className="mb-5">
      <h1 className="text-2xl font-extrabold tracking-tight">{title}</h1>
      {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
    </header>
  );
}
