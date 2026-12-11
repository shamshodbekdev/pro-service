import { Link, Outlet, useRouterState } from "@tanstack/react-router";
import clsx from "clsx";
import { AnimatePresence, motion } from "framer-motion";
import { useQuery } from "@tanstack/react-query";
import {
  Banknote,
  Boxes,
  Calculator,
  ChartNoAxesColumn,
  History,
  Image,
  Menu,
  MessageCircle,
  Megaphone,
  Receipt,
  Settings,
  ShieldCheck,
  Star,
  Store,
  TicketPercent,
  Users,
  X,
  type LucideIcon,
} from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Empty, Spinner } from "@/components/ui";
import { useMe } from "@/hooks/queries";
import { haptic } from "@/lib/telegram";

import { adminApi, adminKeys, type AdminRole, type Counters } from "./api";
import { hasRole } from "./hooks";

interface NavItem {
  to: string;
  key: string;
  icon: LucideIcon;
  min: AdminRole;
  badge?: "pending_review" | "needs_attention" | "open_tickets";
}

const NAV: { group: string; items: NavItem[] }[] = [
  {
    group: "overview",
    items: [
      { to: "/admin", key: "dashboard", icon: ChartNoAxesColumn, min: "support" },
      {
        to: "/admin/payments",
        key: "payments",
        icon: Banknote,
        min: "admin",
        badge: "pending_review",
      },
      {
        to: "/admin/orders",
        key: "orders",
        icon: Receipt,
        min: "support",
        badge: "needs_attention",
      },
      {
        to: "/admin/tickets",
        key: "tickets",
        icon: MessageCircle,
        min: "support",
        badge: "open_tickets",
      },
      { to: "/admin/reviews", key: "reviews", icon: Star, min: "support" },
    ],
  },
  {
    group: "store",
    items: [
      { to: "/admin/products", key: "products", icon: Boxes, min: "support" },
      { to: "/admin/pricing", key: "pricing", icon: Calculator, min: "admin" },
      { to: "/admin/users", key: "users", icon: Users, min: "support" },
      { to: "/admin/promos", key: "promos", icon: TicketPercent, min: "admin" },
      { to: "/admin/banners", key: "banners", icon: Image, min: "admin" },
      { to: "/admin/broadcast", key: "broadcast", icon: Megaphone, min: "admin" },
    ],
  },
  {
    group: "system",
    items: [
      { to: "/admin/settings", key: "settings", icon: Settings, min: "admin" },
      { to: "/admin/admins", key: "admins", icon: ShieldCheck, min: "super_admin" },
      { to: "/admin/audit", key: "audit", icon: History, min: "super_admin" },
    ],
  },
];

function isActive(pathname: string, to: string): boolean {
  return to === "/admin" ? pathname === "/admin" : pathname === to || pathname.startsWith(`${to}/`);
}

/** Menu badge numbers, refreshed every 20 s while the panel is open. */
function useCounters() {
  return useQuery({
    queryKey: adminKeys.counters,
    queryFn: adminApi.counters,
    refetchInterval: 20_000,
  });
}

function Sidebar({
  role,
  pathname,
  onNavigate,
  counters,
}: {
  role: AdminRole;
  pathname: string;
  onNavigate?: () => void;
  counters?: Counters;
}) {
  const { t } = useTranslation();
  return (
    <nav className="flex h-full flex-col gap-5 overflow-y-auto p-4">
      <div className="flex items-center gap-2.5 px-2 pt-1">
        <span className="grid size-9 place-items-center rounded-xl gradient-accent text-white">
          <ShieldCheck className="size-5" />
        </span>
        <div>
          <p className="text-sm leading-tight font-extrabold">Pro Service</p>
          <p className="text-xs text-muted">{t(`admin.roles.${role}`)}</p>
        </div>
      </div>
      {NAV.map(({ group, items }) => {
        const visible = items.filter((i) => hasRole(role, i.min));
        if (!visible.length) return null;
        return (
          <div key={group}>
            <p className="mb-1.5 px-3 text-[11px] font-bold tracking-wider text-muted uppercase">
              {t(`admin.nav_groups.${group}`)}
            </p>
            <ul className="space-y-0.5">
              {visible.map(({ to, key, icon: Icon, badge }) => {
                const active = isActive(pathname, to);
                const count = badge ? (counters?.[badge] ?? 0) : 0;
                return (
                  <li key={to}>
                    <Link
                      to={to}
                      onClick={() => {
                        haptic.select();
                        onNavigate?.();
                      }}
                      aria-current={active ? "page" : undefined}
                      className={clsx(
                        "flex h-10 items-center gap-3 rounded-xl px-3 text-[15px] font-medium transition",
                        active ? "bg-accent-soft text-accent" : "text-text active:bg-surface-2",
                      )}
                    >
                      <Icon className="size-[18px]" strokeWidth={active ? 2.4 : 2} />
                      <span className="min-w-0 flex-1 truncate">{t(`admin.nav.${key}`)}</span>
                      {count > 0 && (
                        <span
                          className={clsx(
                            "min-w-6 rounded-full px-1.5 text-center text-xs leading-6 font-bold text-white tabular-nums",
                            badge === "open_tickets" ? "bg-accent" : "bg-danger",
                          )}
                        >
                          {count > 99 ? "99+" : count}
                        </span>
                      )}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
      <Link
        to="/"
        onClick={onNavigate}
        className="mt-auto flex h-10 items-center gap-3 rounded-xl px-3 text-[15px] font-medium text-muted active:bg-surface-2"
      >
        <Store className="size-[18px]" />
        {t("admin.nav.shop")}
      </Link>
    </nav>
  );
}

export function AdminLayout() {
  const { t } = useTranslation();
  const me = useMe();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const [open, setOpen] = useState(false);
  const counters = useCounters();
  const total = (counters.data?.pending_review ?? 0) + (counters.data?.needs_attention ?? 0);

  if (me.isPending)
    return (
      <div className="grid min-h-screen place-items-center text-accent">
        <Spinner />
      </div>
    );
  const role = me.data?.role ?? null;
  if (role === null)
    return (
      <div className="px-4 pt-10">
        <Empty icon={ShieldCheck} title={t("admin.no_access")} />
      </div>
    );

  return (
    <div className="min-h-screen lg:flex">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 border-r border-line bg-surface lg:block">
        <Sidebar role={role} pathname={pathname} counters={counters.data} />
      </aside>

      <div className="min-w-0 flex-1">
        <div className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b border-line bg-surface/90 px-2 pt-[var(--safe-top)] backdrop-blur-xl lg:hidden">
          <button
            aria-label={t("admin.menu")}
            onClick={() => {
              haptic.tap();
              setOpen(true);
            }}
            className="relative grid size-10 place-items-center rounded-xl text-text active:bg-surface-2"
          >
            <Menu className="size-5" />
            {total > 0 && (
              <span className="absolute top-1.5 right-1.5 size-2.5 rounded-full bg-danger ring-2 ring-surface" />
            )}
          </button>
          <p className="truncate font-bold">{t("admin.title")}</p>
        </div>
        <main className="mx-auto max-w-5xl px-4 pt-5 pb-12 lg:px-8 lg:pt-8">
          <Outlet />
        </main>
      </div>

      <AnimatePresence>
        {open && (
          <>
            <motion.div
              className="fixed inset-0 z-40 bg-black/40 lg:hidden"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setOpen(false)}
            />
            <motion.aside
              className="fixed inset-y-0 left-0 z-50 w-[78%] max-w-72 bg-surface pt-[var(--safe-top)] shadow-2xl lg:hidden"
              initial={{ x: "-100%" }}
              animate={{ x: 0 }}
              exit={{ x: "-100%" }}
              transition={{ type: "spring", stiffness: 420, damping: 40 }}
            >
              <button
                aria-label={t("common.close")}
                onClick={() => setOpen(false)}
                className="absolute top-3 right-3 grid size-9 place-items-center rounded-xl text-muted active:bg-surface-2"
              >
                <X className="size-5" />
              </button>
              <Sidebar
                role={role}
                pathname={pathname}
                counters={counters.data}
                onNavigate={() => setOpen(false)}
              />
            </motion.aside>
          </>
        )}
      </AnimatePresence>
    </div>
  );
}
