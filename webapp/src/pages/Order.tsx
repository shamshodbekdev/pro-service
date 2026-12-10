import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import clsx from "clsx";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  CalendarDays,
  Copy,
  CreditCard,
  Eye,
  KeyRound,
  Star,
  TicketPercent,
  Timer,
  TriangleAlert,
} from "lucide-react";
import { BrandLogo } from "@/components/brand";
import { ReviewSheet } from "@/components/ReviewSheet";
import { useToast } from "@/components/toast";
import { Badge, Button, Card, ErrorState, Row, Skeleton } from "@/components/ui";
import { keys, useConfig } from "@/hooks/queries";
import { useApiError } from "@/hooks/useApiError";
import { useCopy } from "@/hooks/useCopy";
import { useFormat } from "@/hooks/useFormat";
import { api, ApiError } from "@/lib/api";
import { clock } from "@/lib/format";
import { confirm, haptic, openLink } from "@/lib/telegram";
import type { Order, OrderStatus, PaymentMethod } from "@/lib/types";

const TONE: Record<OrderStatus, "warning" | "success" | "danger" | "neutral"> = {
  pending: "warning",
  paid: "success",
  delivered: "success",
  cancelled: "neutral",
  expired: "danger",
  refunded: "neutral",
};

export function StatusBadge({ status }: { status: OrderStatus }) {
  const { t } = useTranslation();
  return <Badge tone={TONE[status]}>{t(`order.status.${status}`)}</Badge>;
}

export function OrderPage({ orderRef }: { orderRef: string }) {
  const { t } = useTranslation();
  const f = useFormat();
  const order = useQuery({
    queryKey: keys.order(orderRef),
    queryFn: () => api.order(orderRef),
    refetchInterval: (q) => (q.state.data?.status === "pending" ? 5000 : false),
  });

  if (order.isError) return <ErrorState error={order.error} onRetry={() => void order.refetch()} />;
  if (order.isPending)
    return (
      <div className="space-y-4">
        <Skeleton className="h-28" />
        <Skeleton className="h-44" />
      </div>
    );
  const o = order.data;

  return (
    <div className="space-y-4">
      <header className="flex items-center justify-between">
        <h1 className="text-xl font-extrabold">{t("order.title", { id: o.public_id })}</h1>
        <StatusBadge status={o.status} />
      </header>
      <Card className="flex items-center gap-3">
        <BrandLogo
          service={o.product.service}
          name={o.product.service_name}
          imageUrl={o.product.image_url}
        />
        <div className="min-w-0 flex-1">
          <p className="truncate font-semibold">{o.product_name}</p>
          <p className="text-xs text-muted">
            {f.duration(o.product.duration_days)}
            {o.is_renewal && ` · ${t("order.renewal")}`}
            {o.auto_renew && ` · ${t("order.auto_renew_on")}`}
          </p>
        </div>
      </Card>
      {o.status === "pending" && <PendingOrder order={o} />}
      {(o.status === "delivered" || o.status === "paid") && <DeliveredOrder order={o} />}
      {(o.status === "expired" || o.status === "cancelled") && <ClosedOrder order={o} />}
      <Card>
        <Row label={t("order.price")} value={f.money(o.price)} />
        {o.discount > 0 && (
          <Row
            label={`${t("order.discount")}${o.promo_code ? ` (${o.promo_code})` : ""}`}
            value={<span className="text-success">−{f.money(o.discount)}</span>}
          />
        )}
        <div className="my-2 border-t border-line" />
        <Row label={t("order.total")} value={f.money(o.total)} strong />
        <div className="mt-2 space-y-0.5 text-xs text-muted">
          <p>
            {t("order.created")}: {f.dateTime(o.created_at)}
          </p>
          {o.paid_at && (
            <p>
              {t("order.paid_at")}: {f.dateTime(o.paid_at)}
            </p>
          )}
        </div>
      </Card>
    </div>
  );
}

function useCountdown(iso: string): number {
  const [left, setLeft] = useState(() => (new Date(iso).getTime() - Date.now()) / 1000);
  useEffect(() => {
    const id = window.setInterval(
      () => setLeft((new Date(iso).getTime() - Date.now()) / 1000),
      1000,
    );
    return () => window.clearInterval(id);
  }, [iso]);
  return left;
}

function PendingOrder({ order }: { order: Order }) {
  const { t } = useTranslation();
  const f = useFormat();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const onError = useApiError();
  const config = useConfig();
  const left = useCountdown(order.expires_at);
  const methods = config.data?.payment_methods ?? ["payme", "click"];
  const [method, setMethod] = useState<PaymentMethod>(
    order.payment?.method ?? order.payment_method ?? methods[0] ?? "payme",
  );
  const [promo, setPromo] = useState("");
  const [promoError, setPromoError] = useState<string | null>(null);
  const update = (o: Order) => qc.setQueryData(keys.order(String(o.id)), o);

  useEffect(() => {
    if (left <= 0) void qc.invalidateQueries({ queryKey: keys.order(String(order.id)) });
  }, [left <= 0, order.id, qc]); // eslint-disable-line react-hooks/exhaustive-deps

  const applyPromo = useMutation({
    mutationFn: (code: string | null) => api.applyPromo(order.id, code),
    onSuccess: (o) => {
      haptic.success();
      update(o);
      setPromo("");
      setPromoError(null);
    },
    onError: (e) => setPromoError(e instanceof ApiError ? e.message : t("common.error")),
  });
  const pay = useMutation({
    mutationFn: () => api.pay(order.id, method),
    onSuccess: (o) => {
      update(o);
      const payment = o.payment;
      if (!payment) return;
      if (payment.test_mode || !payment.pay_url)
        void navigate({ to: "/pay/$externalId", params: { externalId: payment.external_id } });
      else openLink(payment.pay_url);
    },
    onError,
  });
  const cancel = useMutation({
    mutationFn: () => api.cancelOrder(order.id),
    onSuccess: (o) => {
      update(o);
      void qc.invalidateQueries({ queryKey: ["orders"] });
    },
    onError,
  });

  return (
    <>
      <div
        className={clsx(
          "rounded-2xl px-4 py-3 text-center text-sm font-medium",
          left < 120 ? "bg-danger/12 text-danger" : "bg-warning/12 text-warning",
        )}
      >
        <Timer className="mr-1.5 inline size-4 align-[-3px]" />
        {t("order.expires_in", { time: clock(left) })}
      </div>
      <Card>
        <p className="mb-2 text-sm font-semibold">{t("order.promo")}</p>
        {order.promo_code ? (
          <div className="flex items-center justify-between">
            <Badge tone="success" icon={TicketPercent}>
              {order.promo_code}
            </Badge>
            <Button
              size="sm"
              variant="ghost"
              loading={applyPromo.isPending}
              onClick={() => applyPromo.mutate(null)}
            >
              {t("order.remove_promo")}
            </Button>
          </div>
        ) : (
          <div className="flex gap-2">
            <input
              value={promo}
              onChange={(e) => {
                setPromo(e.target.value.toUpperCase());
                setPromoError(null);
              }}
              placeholder={t("product.promo_placeholder")}
              maxLength={32}
              className="h-11 min-w-0 flex-1 rounded-xl border border-line bg-surface-2 px-3 font-mono tracking-wider uppercase outline-none placeholder:font-sans placeholder:tracking-normal placeholder:normal-case focus:border-accent"
            />
            <Button
              variant="secondary"
              disabled={!promo.trim()}
              loading={applyPromo.isPending}
              onClick={() => applyPromo.mutate(promo.trim())}
            >
              {t("product.promo_apply")}
            </Button>
          </div>
        )}
        {promoError && <p className="mt-2 text-sm text-danger">{promoError}</p>}
      </Card>
      <Card>
        <p className="mb-3 text-sm font-semibold">{t("order.method")}</p>
        <div className="grid grid-cols-2 gap-2">
          {methods.map((m) => (
            <button
              key={m}
              onClick={() => {
                haptic.select();
                setMethod(m);
              }}
              className={clsx(
                "flex h-14 items-center justify-center rounded-2xl border text-base font-bold transition",
                m === method
                  ? "border-accent bg-accent-soft ring-1 ring-accent"
                  : "border-line bg-surface",
              )}
            >
              <span className={m === "payme" ? "text-[#33cccc]" : "text-[#0099ff]"}>
                {m === "payme" ? "Payme" : "Click"}
              </span>
            </button>
          ))}
        </div>
      </Card>
      <Button
        size="lg"
        variant="success"
        block
        icon={CreditCard}
        loading={pay.isPending}
        disabled={left <= 0}
        onClick={() => pay.mutate()}
      >
        {t("order.pay", { amount: f.money(order.total) })}
      </Button>
      <Button
        variant="ghost"
        block
        loading={cancel.isPending}
        onClick={async () => {
          if (await confirm(t("order.cancel_confirm"))) cancel.mutate();
        }}
      >
        {t("order.cancel")}
      </Button>
    </>
  );
}

function DeliveredOrder({ order }: { order: Order }) {
  const { t } = useTranslation();
  const f = useFormat();
  const copy = useCopy();
  const qc = useQueryClient();
  const [shown, setShown] = useState(false);
  const [review, setReview] = useState(false);
  const creds = useQuery({
    queryKey: ["credentials", order.id],
    queryFn: () => api.credentials(order.id),
    enabled: shown,
    staleTime: Infinity,
    gcTime: 0,
  });

  return (
    <>
      <Card className="border-success/30">
        <div className="mb-3 flex items-center justify-between">
          <p className="flex items-center gap-2 font-semibold">
            <KeyRound className="size-[18px] text-success" />
            {t("order.credentials")}
          </p>
          {creds.data?.test_mode && <Badge tone="warning">{t("common.test_mode")}</Badge>}
        </div>
        {!shown ? (
          <Button variant="secondary" block icon={Eye} onClick={() => setShown(true)}>
            {t("order.show_credentials")}
          </Button>
        ) : creds.isPending ? (
          <Skeleton className="h-16" />
        ) : creds.isError ? (
          <ErrorState error={creds.error} onRetry={() => void creds.refetch()} />
        ) : (
          <>
            <pre className="rounded-xl bg-surface-2 p-3 font-mono text-sm break-all whitespace-pre-wrap select-all">
              {creds.data.credentials}
            </pre>
            <Button
              className="mt-3"
              variant="secondary"
              block
              icon={Copy}
              onClick={() => void copy(creds.data.credentials)}
            >
              {t("common.copy")}
            </Button>
            {creds.data.valid_until && (
              <p className="mt-3 text-sm text-muted">
                <CalendarDays className="mr-1.5 inline size-4 align-[-3px]" />
                {t("order.valid_until", { date: f.date(creds.data.valid_until) })}
              </p>
            )}
          </>
        )}
        <p className="mt-3 flex gap-2 text-xs leading-relaxed text-muted">
          <TriangleAlert className="size-4 shrink-0 text-warning" />
          {t("order.credentials_hint")}
        </p>
      </Card>
      {order.can_review && (
        <Button variant="soft" block icon={Star} onClick={() => setReview(true)}>
          {t("order.review_prompt")}
        </Button>
      )}
      <ReviewSheet
        order={review ? order : null}
        onClose={() => setReview(false)}
        onDone={() => void qc.invalidateQueries({ queryKey: keys.order(String(order.id)) })}
      />
    </>
  );
}

function ClosedOrder({ order }: { order: Order }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const toast = useToast();
  return (
    <Card className="text-center">
      {order.status === "expired" && (
        <p className="mb-3 text-sm text-muted">{t("order.expired_hint")}</p>
      )}
      <Button
        block
        onClick={() => {
          toast(order.product_name);
          void navigate({
            to: "/product/$productId",
            params: { productId: String(order.product.id) },
          });
        }}
      >
        {t("order.buy_again")}
      </Button>
    </Card>
  );
}
