import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { motion } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { ProductTile } from "@/components/ProductCard";
import { Badge, ErrorState, SectionTitle, Skeleton } from "@/components/ui";
import { keys, useConfig, useMe } from "@/hooks/queries";
import { api } from "@/lib/api";
import { haptic, openLink } from "@/lib/telegram";
import type { Banner } from "@/lib/types";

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
        <div>
          <p className="text-sm text-muted">
            {t("home.greeting", { name: me.data?.first_name ?? "" })}
          </p>
          <h1 className="mt-0.5 text-[26px] leading-tight font-extrabold tracking-tight">
            <span className="text-gradient">{config.data?.brand ?? "Pro Service"}</span>
          </h1>
          <p className="mt-1 text-sm text-muted">{t("home.subtitle")}</p>
        </div>
        {config.data?.test_mode && <Badge tone="warning">{t("common.test_mode")}</Badge>}
      </header>

      <button
        onClick={() => void navigate({ to: "/search" })}
        className="flex h-12 w-full items-center gap-3 rounded-2xl border border-line bg-surface px-4 text-left text-muted"
      >
        <span>🔎</span>
        {t("home.search")}
      </button>

      {banners.isPending ? (
        <Skeleton className="h-36" />
      ) : (
        banners.data && banners.data.length > 0 && <Banners items={banners.data} />
      )}

      <div className="grid grid-cols-4 gap-2">
        {(
          [
            ["/subscriptions", "💎", "quick_subscriptions"],
            ["/referral", "🏆", "quick_referral"],
            ["/reviews", "⭐", "quick_reviews"],
            ["/support", "💬", "quick_support"],
          ] as const
        ).map(([to, icon, key]) => (
          <Link
            key={to}
            to={to}
            onClick={() => haptic.tap()}
            className="flex flex-col items-center gap-1.5 rounded-2xl border border-line bg-surface py-3 active:bg-surface-2"
          >
            <span className="text-xl">{icon}</span>
            <span className="px-1 text-center text-[11px] leading-tight font-medium text-muted">
              {t(`home.${key}`)}
            </span>
          </Link>
        ))}
      </div>

      <section>
        <SectionTitle>{t("home.categories")}</SectionTitle>
        {categories.isError ? (
          <ErrorState error={categories.error} onRetry={() => void categories.refetch()} />
        ) : (
          <div className="grid grid-cols-2 gap-3">
            {categories.isPending
              ? Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-24" />)
              : categories.data.map((c, i) => (
                  <motion.div
                    key={c.id}
                    initial={{ opacity: 0, y: 8 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: i * 0.03 }}
                  >
                    <Link
                      to="/category/$categoryId"
                      params={{ categoryId: String(c.id) }}
                      onClick={() => haptic.tap()}
                      className="flex h-24 flex-col justify-between rounded-card border border-line bg-surface p-4 active:bg-surface-2"
                    >
                      <span className="text-2xl">{c.emoji}</span>
                      <div>
                        <p className="leading-tight font-semibold">{c.name}</p>
                        <p className="text-xs text-muted">
                          {t("home.products_count", { count: c.product_count })}
                        </p>
                      </div>
                    </Link>
                  </motion.div>
                ))}
          </div>
        )}
      </section>

      <section>
        <SectionTitle>{t("home.popular")}</SectionTitle>
        <div className="no-scrollbar -mx-4 flex gap-3 overflow-x-auto px-4 pb-1">
          {popular.isPending
            ? Array.from({ length: 3 }, (_, i) => (
                <Skeleton key={i} className="h-48 w-40 shrink-0" />
              ))
            : popular.data?.items.map((p) => <ProductTile key={p.id} product={p} />)}
        </div>
      </section>

      <section className="grid grid-cols-3 gap-2 text-center text-xs text-muted">
        <div className="rounded-2xl border border-line p-3">
          🛡️<p className="mt-1">{t("home.guarantee")}</p>
        </div>
        <div className="rounded-2xl border border-line p-3">
          ⚡<p className="mt-1">{t("home.instant")}</p>
        </div>
        <div className="rounded-2xl border border-line p-3">
          💬<p className="mt-1">{t("home.support_24")}</p>
        </div>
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
            className="relative h-36 w-full shrink-0 snap-center overflow-hidden rounded-card p-5 text-left"
            style={{ background: b.gradient }}
          >
            {b.image_url && (
              <img
                src={b.image_url}
                alt=""
                className="absolute inset-0 size-full object-cover opacity-60"
              />
            )}
            <div className="relative">
              <p className="text-xl leading-tight font-extrabold text-white drop-shadow">
                {b.title}
              </p>
              <p className="mt-1 max-w-[80%] text-sm text-white/85">{b.subtitle}</p>
            </div>
          </button>
        ))}
      </div>
      {items.length > 1 && (
        <div className="mt-2 flex justify-center gap-1.5">
          {items.map((b, i) => (
            <span
              key={b.id}
              className={`h-1.5 rounded-full transition-all ${i === index ? "w-5 bg-text" : "w-1.5 bg-white/20"}`}
            />
          ))}
        </div>
      )}
    </div>
  );
}
