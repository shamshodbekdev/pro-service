import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import clsx from "clsx";
import { motion } from "framer-motion";
import {
  CircleCheck,
  Flame,
  Headset,
  Repeat,
  ShieldCheck,
  ShoppingBag,
  Star,
  TicketPercent,
  Zap,
} from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { BrandLogo } from "@/components/brand";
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
        <Skeleton className="h-36 rounded-card" />
        <Skeleton className="h-24 rounded-card" />
        <Skeleton className="h-32 rounded-card" />
      </div>
    );

  const p = product.data;
  const total = quote ? quote.total : p.price;

  return (
    <div className="pb-28">
      <motion.section
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        className="rounded-card border border-line bg-surface p-5 shadow-card"
      >
        <div className="flex items-start gap-4">
          <BrandLogo service={p.service} name={p.service_name} imageUrl={p.image_url} size="lg" />
          <div className="min-w-0 flex-1">
            <p className="text-xs font-semibold tracking-wide text-muted uppercase">
              {p.service_name}
            </p>
            <h1 className="mt-0.5 text-xl leading-tight font-extrabold">{p.name}</h1>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              {p.in_stock ? (
                <Badge tone="success" icon={CircleCheck}>
                  {!p.on_demand && p.stock <= 5
                    ? t("catalog.stock_left", { count: p.stock })
                    : t("catalog.in_stock")}
                </Badge>
              ) : (
                <Badge tone="danger">{t("catalog.out_of_stock")}</Badge>
              )}
              {p.is_popular && (
                <Badge tone="warning" icon={Flame}>
                  {t("catalog.popular_badge")}
                </Badge>
              )}
            </div>
          </div>
        </div>
        <div className="mt-4 flex items-end justify-between gap-3 border-t border-line pt-4">
          <div>
            {p.old_price !== null && (
              <p className="text-sm text-muted line-through">{f.money(p.old_price)}</p>
            )}
            <p className="text-2xl font-extrabold tracking-tight">{f.money(p.price)}</p>
          </div>
          <div className="text-right text-xs text-muted">
            {p.rating !== null && (
              <p className="flex items-center justify-end gap-1 text-sm font-semibold text-text">
                <Star className="size-4 fill-warning text-warning" />
                {p.rating.toFixed(1)}
                <span className="font-normal text-muted">({p.reviews_count})</span>
              </p>
            )}
            {p.sold_count > 0 && (
              <p className="mt-0.5">{t("catalog.sold", { count: p.sold_count })}</p>
            )}
          </div>
        </div>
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
                  "rounded-xl border p-3 text-left transition",
                  v.id === p.id
                    ? "border-accent bg-accent-soft ring-1 ring-accent"
                    : "border-line bg-surface",
                )}
              >
                <p className="text-sm font-semibold">{f.duration(v.duration_days)}</p>
                <p className="mt-0.5 text-xs text-muted">{f.money(v.price)}</p>
              </button>
            ))}
          </div>
        </section>
      )}

      <section className="mt-6 grid grid-cols-3 gap-2">
        {(
          [
            [ShieldCheck, "warranty"],
            [Zap, "instant"],
            [Headset, "support"],
          ] as const
        ).map(([Icon, key]) => (
          <div
            key={key}
            className="flex flex-col items-center gap-1.5 rounded-card bg-surface-2 p-3 text-center"
          >
            <Icon className="size-5 text-accent" />
            <p className="text-[11px] leading-tight text-muted">{t(`product.features.${key}`)}</p>
          </div>
        ))}
      </section>

      {(p.description || p.short_description) && (
        <section className="mt-6">
          <SectionTitle>{t("product.description")}</SectionTitle>
          <Card>
            <p className="text-[15px] leading-relaxed whitespace-pre-line">
              {p.description || p.short_description}
            </p>
          </Card>
        </section>
      )}

      {p.in_stock && (
        <section className="mt-6 space-y-3">
          <Card>
            <p className="mb-2 flex items-center gap-2 text-sm font-semibold">
              <TicketPercent className="size-4 text-accent" />
              {t("product.promo")}
            </p>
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
                className="h-11 min-w-0 flex-1 rounded-xl border border-line bg-bg px-3 font-mono tracking-wider uppercase outline-none placeholder:font-sans placeholder:tracking-normal placeholder:normal-case focus:border-accent"
              />
              <Button
                variant="soft"
                disabled={!promo.trim()}
                loading={quoteMutation.isPending}
                onClick={() => quoteMutation.mutate()}
              >
                {t("product.promo_apply")}
              </Button>
            </div>
            {quote && (
              <p className="mt-2 flex items-center gap-1.5 text-sm font-medium text-success">
                <CircleCheck className="size-4" />
                {t("product.promo_applied", { amount: f.money(quote.discount) })}
              </p>
            )}
            {promoError && <p className="mt-2 text-sm text-danger">{promoError}</p>}
          </Card>
          {p.auto_renew_available && (
            <Card className="flex items-center justify-between gap-3">
              <div className="flex items-start gap-3">
                <Repeat className="mt-0.5 size-5 shrink-0 text-accent" />
                <div>
                  <p className="text-sm font-semibold">{t("product.auto_renew")}</p>
                  <p className="mt-0.5 text-xs text-muted">{t("product.auto_renew_hint")}</p>
                </div>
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
                {r.text && <p className="mt-2 text-sm">{r.text}</p>}
                <p className="mt-2 text-xs text-muted">{f.date(r.created_at)}</p>
              </Card>
            ))}
          </div>
        ) : (
          <p className="text-sm text-muted">{t("product.no_reviews")}</p>
        )}
      </section>

      <div className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-surface/95 px-4 pt-3 pb-safe backdrop-blur-xl">
        <div className="mx-auto flex max-w-xl items-center gap-4">
          <div className="shrink-0">
            {quote && <p className="text-xs text-muted line-through">{f.money(p.price)}</p>}
            <p className="text-xl font-extrabold">{f.money(total)}</p>
          </div>
          <Button
            size="lg"
            variant="success"
            block
            icon={ShoppingBag}
            disabled={!p.in_stock || me.isPending}
            loading={buy.isPending}
            onClick={() => (me.data?.registered === false ? setGate(true) : buy.mutate())}
          >
            {p.in_stock ? t("product.buy_short") : t("product.out_of_stock")}
          </Button>
        </div>
      </div>
      <RegisterSheet open={gate} onClose={() => setGate(false)} payload={`product_${p.id}`} />
    </div>
  );
}
