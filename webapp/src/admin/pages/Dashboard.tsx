import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import clsx from "clsx";
import {
  AlertTriangle,
  Banknote,
  ChevronRight,
  Clock,
  FileCheck2,
  MessageCircle,
  Wallet,
  PackageX,
  Receipt,
  Star,
  UserPlus,
  Users,
} from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { BrandLogo } from "@/components/brand";
import { Badge, Card, ErrorState, SectionTitle, Skeleton } from "@/components/ui";
import { useFormat } from "@/hooks/useFormat";

import { adminApi, adminKeys, type Dashboard } from "../api";
import { AdminHeader, Stat } from "../common";
import { usePick } from "../hooks";

export function DashboardPage() {
  const { t } = useTranslation();
  const f = useFormat();
  const pick = usePick();
  const q = useQuery({
    queryKey: adminKeys.dashboard,
    queryFn: adminApi.dashboard,
    refetchInterval: 60_000,
  });

  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (q.isPending)
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-40" />
        <div className="grid grid-cols-2 gap-2.5 md:grid-cols-4">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-24 rounded-card" />
          ))}
        </div>
        <Skeleton className="h-56 rounded-card" />
      </div>
    );
  const d = q.data;
  const attention = [
    {
      to: "/admin/payments",
      search: {},
      icon: FileCheck2,
      n: d.pending_review,
      key: "review",
      tone: "danger" as const,
    },
    {
      to: "/admin/orders",
      search: { status: "needs_attention" },
      icon: AlertTriangle,
      n: d.needs_attention,
      key: "needs_attention",
      tone: "danger" as const,
    },
    {
      to: "/admin/orders",
      search: { status: "paid" },
      icon: PackageX,
      n: d.manual_delivery,
      key: "manual",
      tone: "danger" as const,
    },
    {
      to: "/admin/tickets",
      search: {},
      icon: MessageCircle,
      n: d.open_tickets,
      key: "tickets",
      tone: "warning" as const,
    },
    {
      to: "/admin/reviews",
      search: {},
      icon: Star,
      n: d.pending_reviews,
      key: "reviews",
      tone: "warning" as const,
    },
    {
      to: "/admin/orders",
      search: { status: "awaiting_payment" },
      icon: Clock,
      n: d.pending_orders,
      key: "pending",
      tone: "accent" as const,
    },
  ].filter((a) => a.n > 0);

  return (
    <div className="space-y-6">
      <AdminHeader title={t("admin.nav.dashboard")} subtitle={t("admin.dash.updated")} />

      <div className="grid grid-cols-2 gap-2.5 md:grid-cols-4">
        <Stat
          icon={Banknote}
          tone="success"
          label={t("admin.dash.revenue_today")}
          value={f.money(d.revenue_today)}
          hint={t("admin.dash.orders_n", { count: d.orders_today })}
        />
        <Stat
          icon={Receipt}
          label={t("admin.dash.revenue_month")}
          value={f.money(d.revenue_month)}
          hint={t("admin.dash.orders_n", { count: d.orders_month })}
        />
        <Stat
          icon={Users}
          label={t("admin.dash.users")}
          value={d.users_total}
          hint={t("admin.dash.registered_n", { count: d.users_registered })}
        />
        <Stat
          icon={UserPlus}
          label={t("admin.dash.new_users")}
          value={`+${d.users_today}`}
          hint={t("admin.dash.week_n", { count: d.users_week })}
        />
      </div>

      {d.bitrefill_balance && (
        <Link to="/admin/settings" className="block">
          <Stat
            icon={Wallet}
            tone={d.bitrefill_balance.low ? "danger" : "success"}
            label={t("admin.dash.bitrefill_balance")}
            value={`${d.bitrefill_balance.amount} ${d.bitrefill_balance.currency}`}
            hint={d.bitrefill_balance.low ? t("admin.dash.balance_low") : undefined}
          />
        </Link>
      )}

      {attention.length > 0 && (
        <section>
          <SectionTitle>{t("admin.dash.attention")}</SectionTitle>
          <div className="grid gap-2 md:grid-cols-2">
            {attention.map(({ to, search, icon: Icon, n, key, tone }) => (
              <Link
                key={key}
                to={to}
                search={search}
                className="flex items-center gap-3 rounded-card border border-line bg-surface p-3 shadow-card active:scale-[0.99]"
              >
                <span
                  className={clsx(
                    "grid size-9 place-items-center rounded-xl",
                    tone === "danger" && "bg-danger/12 text-danger",
                    tone === "warning" && "bg-warning/14 text-warning",
                    tone === "accent" && "bg-accent-soft text-accent",
                  )}
                >
                  <Icon className="size-[18px]" />
                </span>
                <span className="flex-1 text-sm font-medium">{t(`admin.dash.attn_${key}`)}</span>
                <span className="text-lg font-extrabold tabular-nums">{n}</span>
                <ChevronRight className="size-4 text-muted" />
              </Link>
            ))}
          </div>
        </section>
      )}

      <section>
        <SectionTitle>{t("admin.dash.revenue_14")}</SectionTitle>
        <Card>
          <RevenueChart days={d.days} />
        </Card>
      </section>

      <div className="grid gap-6 md:grid-cols-2">
        <section>
          <SectionTitle>{t("admin.dash.top")}</SectionTitle>
          <Card className="divide-y divide-line p-0">
            {d.top_products.length === 0 && (
              <p className="p-4 text-sm text-muted">{t("admin.dash.no_sales")}</p>
            )}
            {d.top_products.map((p) => (
              <Link
                key={p.product_id}
                to="/admin/products/$productId"
                params={{ productId: String(p.product_id) }}
                className="flex items-center gap-3 px-4 py-3"
              >
                <BrandLogo service={p.service} name={pick(p.name)} size="sm" />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold">{pick(p.name)}</p>
                  <p className="text-xs text-muted">
                    {t("admin.dash.orders_n", { count: p.orders })}
                  </p>
                </div>
                <p className="text-sm font-bold whitespace-nowrap tabular-nums">
                  {f.money(p.revenue)}
                </p>
              </Link>
            ))}
          </Card>
        </section>
        <section>
          <SectionTitle>{t("admin.dash.low_stock")}</SectionTitle>
          <Card className="divide-y divide-line p-0">
            {d.low_stock.length === 0 && (
              <p className="p-4 text-sm text-muted">{t("admin.dash.stock_ok")}</p>
            )}
            {d.low_stock.map((p) => (
              <Link
                key={p.product_id}
                to="/admin/products/$productId"
                params={{ productId: String(p.product_id) }}
                className="flex items-center gap-3 px-4 py-3"
              >
                <BrandLogo service={p.service} name={pick(p.name)} size="sm" />
                <p className="min-w-0 flex-1 truncate text-sm font-semibold">{pick(p.name)}</p>
                <Badge tone={p.stock === 0 ? "danger" : "warning"} icon={AlertTriangle}>
                  {p.stock}
                </Badge>
              </Link>
            ))}
          </Card>
        </section>
      </div>
    </div>
  );
}

/** Single-series column chart: one hue, 2px gaps, 4px rounded tops, hover/tap tooltip. */
function RevenueChart({ days }: { days: Dashboard["days"] }) {
  const { t } = useTranslation();
  const f = useFormat();
  const [active, setActive] = useState<number | null>(null);
  const max = Math.max(1, ...days.map((d) => d.revenue));
  const total = days.reduce((s, d) => s + d.revenue, 0);
  const shown = active === null ? null : days[active];
  const label = (iso: string) => {
    const [, m, d] = iso.split("-");
    return `${d}.${m}`;
  };
  return (
    <div>
      <div className="mb-3 flex items-baseline justify-between gap-3">
        <div>
          <p className="text-xs text-muted">
            {shown ? label(shown.day) : t("admin.dash.total_14")}
          </p>
          <p className="text-xl font-extrabold tabular-nums">
            {f.money(shown ? shown.revenue : total)}
          </p>
        </div>
        {shown && (
          <p className="text-sm text-muted">{t("admin.dash.orders_n", { count: shown.orders })}</p>
        )}
      </div>
      <div
        className="relative flex h-40 items-end gap-[2px] border-b border-line"
        role="img"
        aria-label={t("admin.dash.revenue_14")}
        onMouseLeave={() => setActive(null)}
      >
        {days.map((d, i) => (
          <button
            key={d.day}
            type="button"
            aria-label={`${label(d.day)}: ${f.money(d.revenue)}`}
            onMouseEnter={() => setActive(i)}
            onFocus={() => setActive(i)}
            onClick={() => setActive(i === active ? null : i)}
            className="group flex h-full flex-1 items-end justify-center"
          >
            <span
              className={clsx(
                "block w-full max-w-6 rounded-t-[4px] transition-opacity",
                d.revenue > 0 ? "bg-accent" : "bg-line",
                active !== null && active !== i && "opacity-40",
              )}
              style={{ height: d.revenue > 0 ? `${Math.max(3, (d.revenue / max) * 100)}%` : "2px" }}
            />
          </button>
        ))}
      </div>
      <div className="mt-1.5 flex justify-between text-[11px] text-muted tabular-nums">
        <span>{label(days[0]?.day ?? "--")}</span>
        <span>{label(days[days.length - 1]?.day ?? "--")}</span>
      </div>
    </div>
  );
}
