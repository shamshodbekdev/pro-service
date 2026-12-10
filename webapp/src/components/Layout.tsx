import { Link, Outlet, useRouterState } from "@tanstack/react-router";
import clsx from "clsx";
import { House, LayoutGrid, Receipt, UserRound } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { useTelegramBackButton } from "@/hooks/useBackButton";
import { haptic } from "@/lib/telegram";

const TABS = [
  { to: "/", key: "home", icon: House },
  { to: "/catalog", key: "catalog", icon: LayoutGrid },
  { to: "/orders", key: "orders", icon: Receipt },
  { to: "/profile", key: "profile", icon: UserRound },
] as const;

const TAB_PATHS = new Set<string>(TABS.map((t) => t.to));

export function Layout() {
  useTelegramBackButton();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const showTabs = TAB_PATHS.has(pathname);
  if (pathname === "/admin" || pathname.startsWith("/admin/")) return <Outlet />;
  return (
    <div className="mx-auto min-h-screen max-w-xl">
      <main
        className={clsx("px-4 pt-[calc(var(--safe-top)+0.75rem)]", showTabs ? "pb-28" : "pb-10")}
      >
        <Outlet />
      </main>
      {showTabs && <TabBar pathname={pathname} />}
    </div>
  );
}

function TabBar({ pathname }: { pathname: string }) {
  const { t } = useTranslation();
  return (
    <nav className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-surface/90 pb-safe backdrop-blur-xl">
      <div className="mx-auto grid max-w-xl grid-cols-4 px-2 pt-1.5">
        {TABS.map(({ to, key, icon: Icon }) => {
          const active = pathname === to;
          return (
            <Link
              key={to}
              to={to}
              onClick={() => haptic.select()}
              aria-current={active ? "page" : undefined}
              className="flex flex-col items-center gap-1 py-1"
            >
              <span
                className={clsx(
                  "grid h-8 w-14 place-items-center rounded-full transition",
                  active ? "bg-accent-soft text-accent" : "text-muted",
                )}
              >
                <Icon className="size-[21px]" strokeWidth={active ? 2.4 : 2} />
              </span>
              <span
                className={clsx("text-[11px] font-semibold", active ? "text-accent" : "text-muted")}
              >
                {t(`nav.${key}`)}
              </span>
            </Link>
          );
        })}
      </div>
    </nav>
  );
}

export function PageHeader({
  title,
  subtitle,
  action,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <header className="mb-5 flex items-start justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-[26px] leading-tight font-extrabold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
      </div>
      {action}
    </header>
  );
}
