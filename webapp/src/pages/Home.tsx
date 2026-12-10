import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import clsx from "clsx";
import { motion } from "framer-motion";
import {
  ChevronRight,
  CalendarClock,
  FlaskConical,
  Headset,
  MessageCircle,
  Search,
  ShieldCheck,
  Star,
  Trophy,
  Zap,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { categoryIcon } from "@/lib/brands";
import { ProductTile } from "@/components/ProductCard";
import { Badge, ErrorState, SectionTitle, Skeleton } from "@/components/ui";
import { keys, useConfig, useMe } from "@/hooks/queries";
import { api } from "@/lib/api";
import { haptic, openLink } from "@/lib/telegram";
import type { Banner } from "@/lib/types";

const QUICK = [
  { to: "/subscriptions", icon: CalendarClock, key: "quick_subscriptions" },
  { to: "/referral", icon: Trophy, key: "quick_referral" },
  { to: "/reviews", icon: Star, key: "quick_reviews" },
  { to: "/support", icon: MessageCircle, key: "quick_support" },
] as const;

export function HomePage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const me = useMe();
  const config = useConfig();
  const categories = useQuery({ queryKey: keys.categories, queryFn: api.categories });
  const banners = useQuery({ queryKey: keys.banners, queryFn: api.banners });
  const popular = useQuery({
    queryKey: keys.products({ popular: true }),
    queryFn: () => api.products({ popular: true, sort: "popular", per_page: 12 }),
  });

  return (
    <div className="space-y-7">
      <header className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm text-muted">
            {t("home.greeting", { name: me.data?.first_name ?? "" })}
          </p>
          <h1 className="mt-0.5 text-[26px] leading-tight font-extrabold tracking-tight">
            {config.data?.brand ?? "Pro Service"}
          </h1>
        </div>
        {config.data?.test_mode && (
          <Badge tone="warning" icon={FlaskConical}>
            {t("common.test_mode")}
          </Badge>
        )}
      </header>

      <button
        onClick={() => void navigate({ to: "/catalog", search: { focus: true } })}
        className="flex h-12 w-full items-center gap-3 rounded-xl border border-line bg-surface px-4 text-left text-muted shadow-card"
      >
        <Search className="size-[18px]" />
        {t("home.search")}
      </button>

      {banners.isPending ? (
        <Skeleton className="h-36 rounded-card" />
      ) : (
        banners.data && banners.data.length > 0 && <Banners items={banners.data} />
      )}

      <div className="grid grid-cols-4 gap-2">
        {QUICK.map(({ to, icon: Icon, key }) => (
          <Link
            key={to}
            to={to}
            onClick={() => haptic.tap()}
            className="flex flex-col items-center gap-2 rounded-card border border-line bg-surface px-1 py-3 shadow-card active:scale-[0.98]"
          >
            <span className="grid size-10 place-items-center rounded-xl bg-accent-soft text-accent">
              <Icon className="size-5" />
            </span>
            <span className="text-center text-[11px] leading-tight font-semibold">
              {t(`home.${key}`)}
            </span>
          </Link>
        ))}
      </div>

      <section>
        <SectionTitle
          action={
            <Link
              to="/catalog"
              className="inline-flex items-center text-sm font-semibold text-accent"
            >
              {t("home.see_all")}
              <ChevronRight className="size-4" />
            </Link>
          }
        >
          {t("home.categories")}
        </SectionTitle>
        {categories.isError ? (
          <ErrorState error={categories.error} onRetry={() => void categories.refetch()} />
        ) : (
          <div className="grid grid-cols-2 gap-2.5">
            {categories.isPending
              ? Array.from({ length: 6 }, (_, i) => (
                  <Skeleton key={i} className="h-[68px] rounded-card" />
                ))
              : categories.data.map((c, i) => {
                  const Icon = categoryIcon(c.slug);
                  return (
                    <motion.div
                      key={c.id}
                      initial={{ opacity: 0, y: 6 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ delay: i * 0.025 }}
                    >
                      <Link
                        to="/catalog"
                        search={{ category: c.id }}
                        onClick={() => haptic.tap()}
                        className="flex items-center gap-3 rounded-card border border-line bg-surface p-3 shadow-card active:scale-[0.99]"
                      >
                        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent">
                          <Icon className="size-5" />
                        </span>
                        <span className="min-w-0">
                          <span className="block truncate text-sm font-semibold">{c.name}</span>
                          <span className="block text-xs text-muted">
                            {t("home.products_count", { count: c.product_count })}
                          </span>
                        </span>
                      </Link>
                    </motion.div>
                  );
                })}
          </div>
        )}
      </section>

      <section>
        <SectionTitle>{t("home.popular")}</SectionTitle>
        <div className="no-scrollbar -mx-4 flex gap-3 overflow-x-auto px-4 pb-2">
          {popular.isPending
            ? Array.from({ length: 3 }, (_, i) => (
                <Skeleton key={i} className="h-48 w-[152px] shrink-0 rounded-card" />
              ))
            : popular.data?.items.map((p) => <ProductTile key={p.id} product={p} />)}
        </div>
      </section>

      <section className="grid grid-cols-3 gap-2">
        {(
          [
            [ShieldCheck, "guarantee"],
            [Zap, "instant"],
            [Headset, "support_24"],
          ] as const
        ).map(([Icon, key]) => (
          <div
            key={key}
            className="flex flex-col items-center gap-1.5 rounded-card bg-surface-2 p-3 text-center"
          >
            <Icon className="size-5 text-accent" />
            <p className="text-[11px] leading-tight font-medium text-muted">{t(`home.${key}`)}</p>
          </div>
        ))}
      </section>
    </div>
  );
}

function Banners({ items }: { items: Banner[] }) {
  const navigate = useNavigate();
  const [index, setIndex] = useState(0);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (items.length < 2) return;
    const id = window.setInterval(() => {
      const el = ref.current;
      if (!el) return;
      const next = (Math.round(el.scrollLeft / el.clientWidth) + 1) % items.length;
      el.scrollTo({ left: next * el.clientWidth, behavior: "smooth" });
    }, 5000);
    return () => window.clearInterval(id);
  }, [items.length]);

  const open = (b: Banner) => {
    haptic.tap();
    if (b.product_id)
      void navigate({ to: "/product/$productId", params: { productId: String(b.product_id) } });
    else if (b.link) openLink(b.link);
  };

  return (
    <div>
      <div
        ref={ref}
        onScroll={(e) =>
          setIndex(Math.round(e.currentTarget.scrollLeft / e.currentTarget.clientWidth))
        }
        className="no-scrollbar flex snap-x snap-mandatory overflow-x-auto rounded-card"
      >
        {items.map((b) => (
          <button
            key={b.id}
            onClick={() => open(b)}
            className={clsx(
              "relative h-36 w-full shrink-0 snap-center overflow-hidden rounded-card p-5 text-left",
              isTailwindGradient(b.gradient) ? ["bg-linear-135", b.gradient] : "gradient-accent",
            )}
            style={
              isTailwindGradient(b.gradient) || !b.gradient ? undefined : { background: b.gradient }
            }
          >
            {b.image_url && (
              <img
                src={b.image_url}
                alt=""
                className="absolute inset-0 size-full object-cover opacity-60"
              />
            )}
            <div className="relative">
              <p className="text-xl leading-tight font-extrabold text-white drop-shadow-sm">
                {b.title}
              </p>
              <p className="mt-1 max-w-[80%] text-sm text-white/90">{b.subtitle}</p>
            </div>
            <ChevronRight className="absolute right-4 bottom-4 size-5 text-white/80" />
          </button>
        ))}
      </div>
      {items.length > 1 && (
        <div className="mt-2 flex justify-center gap-1.5">
          {items.map((b, i) => (
            <span
              key={b.id}
              className={`h-1.5 rounded-full transition-all ${i === index ? "w-5 bg-accent" : "w-1.5 bg-line"}`}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function isTailwindGradient(value: string): boolean {
  return /^(from|via|to)-/.test(value);
}
