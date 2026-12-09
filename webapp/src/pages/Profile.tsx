import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import clsx from "clsx";
import { useTranslation } from "react-i18next";

import { Card, ErrorState, Skeleton } from "@/components/ui";
import { keys } from "@/hooks/queries";
import { useApiError } from "@/hooks/useApiError";
import { useFormat } from "@/hooks/useFormat";
import { changeLanguage, LANGUAGES } from "@/i18n";
import { api } from "@/lib/api";
import { haptic } from "@/lib/telegram";
import type { Lang } from "@/lib/types";

export function ProfilePage() {
  const { t } = useTranslation();
  const f = useFormat();
  const qc = useQueryClient();
  const onError = useApiError();
  const profile = useQuery({ queryKey: keys.profile, queryFn: api.profile });
  const setLang = useMutation({
    mutationFn: (lang: Lang) => api.setLanguage(lang),
    onMutate: (lang) => changeLanguage(lang),
    onSuccess: (me) => {
      qc.setQueryData(keys.me, me);
      void qc.invalidateQueries();
    },
    onError,
  });

  if (profile.isError)
    return <ErrorState error={profile.error} onRetry={() => void profile.refetch()} />;
  if (profile.isPending) return <Skeleton className="h-72" />;
  const p = profile.data;
  const initials = (p.me.full_name ?? p.me.first_name)
    .split(/\s+/)
    .map((w) => w[0] ?? "")
    .join("")
    .slice(0, 2)
    .toUpperCase();
  const stats = [
    [t("profile.purchases"), String(p.purchases)],
    [t("profile.spent"), f.money(p.spent)],
    [t("profile.subscriptions"), String(p.active_subscriptions)],
    [t("profile.points"), String(p.me.points)],
  ] as const;
  const menu = [
    ["/orders", "🧾", "orders"],
    ["/subscriptions", "💎", "subscriptions"],
    ["/referral", "🏆", "referral"],
    ["/reviews", "⭐", "reviews"],
    ["/support", "💬", "support"],
  ] as const;

  return (
    <div className="space-y-5">
      <div className="flex items-center gap-4">
        <div className="grid size-16 place-items-center rounded-3xl gradient-accent text-xl font-extrabold text-white">
          {initials}
        </div>
        <div className="min-w-0">
          <h1 className="truncate text-xl font-extrabold">{p.me.full_name ?? p.me.first_name}</h1>
          <p className="text-sm text-muted">
            {p.me.username ? `@${p.me.username}` : p.me.phone}
            {p.me.registered_at &&
              ` · ${t("profile.member_since", { date: f.date(p.me.registered_at) })}`}
          </p>
        </div>
      </div>
      <div className="grid grid-cols-2 gap-2.5">
        {stats.map(([label, value]) => (
          <Card key={label} className="p-3.5">
            <p className="text-xs text-muted">{label}</p>
            <p className="mt-1 text-lg font-extrabold">{value}</p>
          </Card>
        ))}
      </div>
      <Card className="p-2">
        {menu.map(([to, icon, key]) => (
          <Link
            key={to}
            to={to}
            onClick={() => haptic.tap()}
            className="flex items-center gap-3 rounded-xl px-3 py-3 active:bg-surface-2"
          >
            <span className="text-lg">{icon}</span>
            <span className="flex-1 font-medium">{t(`profile.menu.${key}`)}</span>
            <span className="text-muted">›</span>
          </Link>
        ))}
      </Card>
      <section>
        <p className="mb-2 text-sm font-semibold text-muted">🌐 {t("profile.language")}</p>
        <div className="grid grid-cols-3 gap-2">
          {LANGUAGES.map((l) => (
            <button
              key={l.code}
              onClick={() => {
                haptic.select();
                setLang.mutate(l.code);
              }}
              className={clsx(
                "rounded-2xl border p-3 text-sm font-semibold transition",
                f.lang === l.code ? "border-accent bg-accent/12" : "border-line bg-surface",
              )}
            >
              <span className="block text-xl">{l.flag}</span>
              {l.label}
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
