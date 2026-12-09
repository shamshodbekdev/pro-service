import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import clsx from "clsx";
import { motion } from "framer-motion";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ServiceIcon } from "@/components/ProductCard";
import { RegisterSheet } from "@/components/RegisterSheet";
import {
  Badge,
  Button,
  Card,
  ErrorState,
  SectionTitle,
  Skeleton,
  Stars,
  Toggle,
} from "@/components/ui";
import { keys, useMe } from "@/hooks/queries";
import { useApiError } from "@/hooks/useApiError";
import { useFormat } from "@/hooks/useFormat";
import { api, ApiError } from "@/lib/api";
import { haptic } from "@/lib/telegram";
import type { PromoQuote } from "@/lib/types";

export function ProductPage({ productId }: { productId: number }) {
  const { t } = useTranslation();
  const f = useFormat();
  const navigate = useNavigate();
  const onError = useApiError();
  const me = useMe();
  const product = useQuery({
    queryKey: keys.product(productId),
    queryFn: () => api.product(productId),
  });
  const variants = useQuery({
    queryKey: keys.variants(productId),
    queryFn: () => api.variants(productId),
  });
  const reviews = useQuery({
    queryKey: keys.productReviews(productId),
    queryFn: () => api.productReviews(productId),
  });

  const [promo, setPromo] = useState("");
  const [quote, setQuote] = useState<PromoQuote | null>(null);
  const [promoError, setPromoError] = useState<string | null>(null);
  const [autoRenew, setAutoRenew] = useState(false);
  const [gate, setGate] = useState(false);

  const quoteMutation = useMutation({
    mutationFn: () => api.quotePromo(productId, promo.trim()),
    onSuccess: (q) => {
      haptic.success();
      setQuote(q);
      setPromoError(null);
    },
    onError: (e) => {
      haptic.error();
      setQuote(null);
      setPromoError(e instanceof ApiError ? e.message : t("common.error"));
    },
  });

  const buy = useMutation({
    mutationFn: () => api.createOrder(productId, quote?.code, autoRenew),
    onSuccess: (order) => {
      haptic.success();
      void navigate({ to: "/order/$orderId", params: { orderId: String(order.id) } });
    },
    onError: (e) => {
      if (e instanceof ApiError && e.code === "not_registered") setGate(true);
      else onError(e);
    },
  });

  if (product.isError)
    return <ErrorState error={product.error} onRetry={() => void product.refetch()} />;
  if (product.isPending)
    return (
      <div className="space-y-4">
        <Skeleton className="h-40" />
        <Skeleton className="h-24" />
        <Skeleton className="h-32" />
      </div>
    );

  const p = product.data;
  const total = quote ? quote.total : p.price;

  return (
    <div className="pb-24">
      <motion.section
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        className="relative overflow-hidden rounded-[28px] border border-line bg-gradient-to-br from-accent/20 via-surface to-accent-2/10 p-5"
      >
        <div className="flex items-start gap-4">
          <ServiceIcon product={p} size="lg" />
          <div className="min-w-0 flex-1">
            <p className="text-xs font-semibold tracking-wide text-muted uppercase">
              {p.service_name}
            </p>
            <h1 className="mt-0.5 text-xl leading-tight font-extrabold">{p.name}</h1>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              {p.in_stock ? (
                <Badge tone="success">
                  ●{" "}
                  {p.stock <= 5
                    ? t("catalog.stock_left", { count: p.stock })
                    : t("catalog.in_stock")}
                </Badge>
              ) : (
                <Badge tone="danger">{t("catalog.out_of_stock")}</Badge>
              )}
              {p.is_popular && <Badge tone="accent">🔥 {t("catalog.popular_badge")}</Badge>}
              {p.sold_count > 0 && <Badge>{t("catalog.sold", { count: p.sold_count })}</Badge>}
            </div>
          </div>
        </div>
        {p.rating !== null && (
          <div className="mt-4 flex items-center gap-2 text-sm">
            <Stars value={p.rating} />
            <span className="font-semibold">{p.rating.toFixed(1)}</span>
            <span className="text-muted">· {t("reviews.count", { count: p.reviews_count })}</span>
          </div>
        )}
      </motion.section>

      {variants.data && variants.data.length > 1 && (
        <section className="mt-6">
          <SectionTitle>{t("product.duration")}</SectionTitle>
          <div className="grid grid-cols-3 gap-2">
            {variants.data.map((v) => (
              <button
                key={v.id}
                onClick={() => {
                  haptic.select();
                  setQuote(null);
                  void navigate({
                    to: "/product/$productId",
                    params: { productId: String(v.id) },
                    replace: true,
                  });
                }}
                className={clsx(
                  "rounded-2xl border p-3 text-left transition",
                  v.id === p.id ? "border-accent bg-accent/12" : "border-line bg-surface",
                )}
              >
                <p className="text-sm font-semibold">{f.duration(v.duration_days)}</p>
                <p className="mt-0.5 text-xs text-muted">{f.money(v.price)}</p>
              </button>
            ))}
          </div>
        </section>
      )}

      <section className="mt-6 grid grid-cols-3 gap-2 text-center text-[11px] leading-tight text-muted">
        <div className="rounded-2xl bg-surface p-3">
          🛡️<p className="mt-1">{t("product.features.warranty")}</p>
        </div>
        <div className="rounded-2xl bg-surface p-3">
          ⚡<p className="mt-1">{t("product.features.instant")}</p>
        </div>
        <div className="rounded-2xl bg-surface p-3">
          💬<p className="mt-1">{t("product.features.support")}</p>
        </div>
      </section>

      {(p.description || p.short_description) && (
        <section className="mt-6">
          <SectionTitle>{t("product.description")}</SectionTitle>
          <Card>
            <p className="text-[15px] leading-relaxed whitespace-pre-line text-text/90">
              {p.description || p.short_description}
            </p>
          </Card>
        </section>
      )}

      {p.in_stock && (
        <section className="mt-6 space-y-3">
          <Card>
            <p className="mb-2 text-sm font-semibold">{t("product.promo")}</p>
            <div className="flex gap-2">
              <input
                value={promo}
                onChange={(e) => {
                  setPromo(e.target.value.toUpperCase());
                  setPromoError(null);
                  setQuote(null);
                }}
                placeholder={t("product.promo_placeholder")}
                maxLength={32}
                autoCapitalize="characters"
                className="h-11 min-w-0 flex-1 rounded-xl border border-line bg-bg px-3 font-mono tracking-wider uppercase outline-none focus:border-accent"
              />
              <Button
                variant="secondary"
                disabled={!promo.trim()}
                loading={quoteMutation.isPending}
                onClick={() => quoteMutation.mutate()}
              >
                {t("product.promo_apply")}
              </Button>
            </div>
            {quote && (
              <p className="mt-2 text-sm font-medium text-success">
                ✓ {t("product.promo_applied", { amount: f.money(quote.discount) })}
              </p>
            )}
            {promoError && <p className="mt-2 text-sm text-danger">{promoError}</p>}
          </Card>
          {p.auto_renew_available && (
            <Card className="flex items-center justify-between gap-3">
              <div>
                <p className="text-sm font-semibold">🔄 {t("product.auto_renew")}</p>
                <p className="mt-0.5 text-xs text-muted">{t("product.auto_renew_hint")}</p>
              </div>
              <Toggle checked={autoRenew} onChange={setAutoRenew} label={t("product.auto_renew")} />
            </Card>
          )}
        </section>
      )}

      <section className="mt-6">
        <SectionTitle>{t("product.reviews")}</SectionTitle>
        {reviews.data && reviews.data.items.length > 0 ? (
          <div className="space-y-2.5">
            {reviews.data.items.slice(0, 5).map((r) => (
              <Card key={r.id}>
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold">{r.author}</span>
                  <Stars value={r.rating} />
                </div>
                {r.text && <p className="mt-2 text-sm text-text/85">{r.text}</p>}
                <p className="mt-2 text-xs text-muted">{f.date(r.created_at)}</p>
              </Card>
            ))}
          </div>
        ) : (
          <p className="text-sm text-muted">{t("product.no_reviews")}</p>
        )}
      </section>

      <div className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-bg/90 px-4 pt-3 pb-safe backdrop-blur-xl">
        <div className="mx-auto flex max-w-xl items-center gap-4">
          <div className="shrink-0">
            {(quote ?? p.old_price !== null) && (
              <p className="text-xs text-muted line-through">
                {f.money(quote ? p.price : (p.old_price ?? 0))}
              </p>
            )}
            <p className="text-xl font-extrabold">{f.money(total)}</p>
          </div>
          <Button
            size="lg"
            block
            disabled={!p.in_stock || me.isPending}
            loading={buy.isPending}
            onClick={() => (me.data?.registered === false ? setGate(true) : buy.mutate())}
          >
            {p.in_stock ? t("product.buy", { price: f.money(total) }) : t("product.out_of_stock")}
          </Button>
        </div>
      </div>
      <RegisterSheet open={gate} onClose={() => setGate(false)} payload={`product_${p.id}`} />
    </div>
  );
}
