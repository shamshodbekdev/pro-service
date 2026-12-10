import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import clsx from "clsx";
import {
  CalendarClock,
  Check,
  MessageCircle,
  Monitor,
  Moon,
  Receipt,
  ShieldCheck,
  Star,
  Sun,
  Trophy,
  type LucideIcon,
} from "lucide-react";
import { useTranslation } from "react-i18next";

import { PageHeader } from "@/components/Layout";
import { ErrorState, ListItem, SectionTitle, Skeleton } from "@/components/ui";
import { keys } from "@/hooks/queries";
import { useApiError } from "@/hooks/useApiError";
import { useFormat } from "@/hooks/useFormat";
import { changeLanguage, LANGUAGES } from "@/i18n";
import { api } from "@/lib/api";
import { haptic } from "@/lib/telegram";
import { setThemeMode, useTheme, type ThemeMode } from "@/lib/theme";
import type { Lang } from "@/lib/types";

const THEMES: { mode: ThemeMode; icon: LucideIcon }[] = [
  { mode: "system", icon: Monitor },
  { mode: "light", icon: Sun },
  { mode: "dark", icon: Moon },
];

export function ProfilePage() {
  const { t } = useTranslation();
  const f = useFormat();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const onError = useApiError();
  const theme = useTheme();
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
  if (profile.isPending)
    return (
      <div className="space-y-4">
        <Skeleton className="h-20 rounded-card" />
        <Skeleton className="h-40 rounded-card" />
        <Skeleton className="h-64 rounded-card" />
      </div>
    );
  const p = profile.data;
  const name = p.me.full_name ?? p.me.first_name;
  const initials = name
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
  const go = (to: "/orders" | "/subscriptions" | "/referral" | "/reviews" | "/support") =>
    void navigate({ to });

  return (
    <div className="space-y-6">
      <PageHeader title={t("profile.title")} />
      <div className="flex items-center gap-4 rounded-card border border-line bg-surface p-4 shadow-card">
        <div className="grid size-14 shrink-0 place-items-center rounded-2xl gradient-accent text-lg font-extrabold text-white">
          {initials}
        </div>
        <div className="min-w-0">
          <p className="truncate text-lg font-bold">{name}</p>
          <p className="truncate text-sm text-muted">
            {p.me.username ? `@${p.me.username}` : p.me.phone}
            {p.me.registered_at &&
              ` · ${t("profile.member_since", { date: f.date(p.me.registered_at) })}`}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2.5">
        {stats.map(([label, value]) => (
          <div key={label} className="rounded-card border border-line bg-surface p-3.5 shadow-card">
            <p className="text-xs text-muted">{label}</p>
            <p className="mt-1 text-base font-extrabold whitespace-nowrap min-[380px]:text-lg">
              {value}
            </p>
          </div>
        ))}
      </div>

      <div className="divide-y divide-line overflow-hidden rounded-card border border-line bg-surface shadow-card">
        <ListItem icon={Receipt} label={t("profile.menu.orders")} onClick={() => go("/orders")} />
        <ListItem
          icon={CalendarClock}
          label={t("profile.menu.subscriptions")}
          onClick={() => go("/subscriptions")}
        />
        <ListItem
          icon={Trophy}
          tone="warning"
          label={t("profile.menu.referral")}
          onClick={() => go("/referral")}
        />
        <ListItem
          icon={Star}
          tone="warning"
          label={t("profile.menu.reviews")}
          onClick={() => go("/reviews")}
        />
        <ListItem
          icon={MessageCircle}
          tone="success"
          label={t("profile.menu.support")}
          onClick={() => go("/support")}
        />
        {p.me.role && (
          <ListItem
            icon={ShieldCheck}
            tone="danger"
            label={t("admin.title")}
            onClick={() => void navigate({ to: "/admin" })}
          />
        )}
      </div>

      <section>
        <SectionTitle>{t("profile.theme")}</SectionTitle>
        <div
          className="grid grid-cols-3 gap-1 rounded-xl bg-surface-2 p-1"
          role="radiogroup"
          aria-label={t("profile.theme")}
        >
          {THEMES.map(({ mode, icon: Icon }) => (
            <button
              key={mode}
              role="radio"
              aria-checked={theme.mode === mode}
              onClick={() => {
                haptic.select();
                setThemeMode(mode);
              }}
              className={clsx(
                "flex h-10 items-center justify-center gap-1.5 rounded-lg text-sm font-semibold transition",
                theme.mode === mode ? "bg-surface text-text shadow-card" : "text-muted",
              )}
            >
              <Icon className="size-4" />
              {t(`theme.${mode}`)}
            </button>
          ))}
        </div>
      </section>

      <section>
        <SectionTitle>{t("profile.language")}</SectionTitle>
        <div className="divide-y divide-line overflow-hidden rounded-card border border-line bg-surface shadow-card">
          {LANGUAGES.map((l) => (
            <button
              key={l.code}
              onClick={() => {
                haptic.select();
                setLang.mutate(l.code);
              }}
              className="flex w-full items-center gap-3 px-4 py-3.5 text-left active:bg-surface-2"
            >
              <span className="w-8 text-xs font-bold text-muted uppercase">{l.code}</span>
              <span className="flex-1 font-medium">{l.label}</span>
              {f.lang === l.code && <Check className="size-5 text-accent" />}
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
