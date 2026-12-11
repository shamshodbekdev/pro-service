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
  FileCheck2,
  KeyRound,
  Package,
  Paperclip,
  Star,
  TicketPercent,
  Timer,
  TriangleAlert,
  Undo2,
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
import { confirm, haptic } from "@/lib/telegram";
import type { Order, OrderStatus, PayCard } from "@/lib/types";

const TONE: Record<OrderStatus, "warning" | "success" | "danger" | "neutral" | "accent"> = {
  awaiting_payment: "warning",
  pending_review: "accent",
  paid: "success",
  delivering: "accent",
  delivered: "success",
  rejected: "danger",
  expired: "danger",
  cancelled: "neutral",
  needs_attention: "accent",
  refunded: "neutral",
};

/** Statuses the page keeps refreshing: something is about to change on our side. */
const LIVE: OrderStatus[] = [
  "awaiting_payment",
  "pending_review",
  "paid",
  "delivering",
  "needs_attention",
  "rejected",
];

const RECEIPT_TYPES = "image/jpeg,image/png,image/webp,application/pdf";

function formatCard(number: string): string {
  return number.replace(/\D/g, "").replace(/(.{4})(?=.)/g, "$1 ");
}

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
    refetchInterval: (q) => {
      const status = q.state.data?.status;
      if (!status || !LIVE.includes(status)) return false;
      return status === "awaiting_payment" || status === "rejected" ? 15_000 : 5_000;
    },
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
      {(o.status === "awaiting_payment" || o.status === "rejected") && <PendingOrder order={o} />}
      {o.status === "pending_review" && <UnderReview order={o} />}
      {(o.status === "paid" || o.status === "delivering" || o.status === "needs_attention") && (
        <Preparing />
      )}
      {o.status === "delivered" && <DeliveredOrder order={o} />}
      {o.status === "refunded" && (
        <Card className="flex gap-3 text-sm">
          <Undo2 className="size-5 shrink-0 text-muted" />
          <p>{t("order.refunded_hint")}</p>
        </Card>
      )}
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

function CardBlock({ card, amount }: { card: PayCard; amount: string }) {
  const { t } = useTranslation();
  const copy = useCopy();
  const number = formatCard(card.number);
  return (
    <Card className="space-y-3">
      <div className="flex items-center justify-between">
        <p className="text-sm font-semibold">{t("order.pay_to_card")}</p>
        <Badge tone="accent" icon={CreditCard}>
          {card.card_type.toUpperCase()}
        </Badge>
      </div>
      <button
        onClick={() => void copy(card.number)}
        className="flex w-full items-center justify-between gap-3 rounded-2xl bg-surface-2 px-4 py-3 text-left active:scale-[0.99]"
        aria-label={t("order.copy_card")}
      >
        <span className="font-mono text-lg font-bold tracking-wider tabular-nums">{number}</span>
        <Copy className="size-5 shrink-0 text-accent" />
      </button>
      <div className="text-sm">
        <p className="font-semibold">{card.holder_name}</p>
        {card.bank && <p className="text-xs text-muted">{card.bank}</p>}
      </div>
      <button
        onClick={() => void copy(amount.replace(/\D/g, ""))}
        className="flex w-full items-center justify-between rounded-2xl border border-line px-4 py-3"
        aria-label={t("order.copy_amount")}
      >
        <span className="text-sm text-muted">{t("order.amount_exact")}</span>
        <span className="flex items-center gap-2 text-base font-extrabold">
          {amount}
          <Copy className="size-4 text-accent" />
        </span>
      </button>
    </Card>
  );
}

function PendingOrder({ order }: { order: Order }) {
  const { t } = useTranslation();
  const f = useFormat();
  const qc = useQueryClient();
  const onError = useApiError();
  const config = useConfig();
  const toast = useToast();
  const left = useCountdown(order.expires_at);
  const [promo, setPromo] = useState("");
  const [promoError, setPromoError] = useState<string | null>(null);
  const update = (o: Order) => qc.setQueryData(keys.order(String(o.id)), o);
  const maxBytes = config.data?.receipt_max_bytes ?? 10 * 1024 * 1024;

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
  const upload = useMutation({
    mutationFn: (file: File) => api.uploadReceipt(order.id, file),
    onSuccess: (o) => {
      haptic.success();
      update(o);
      void qc.invalidateQueries({ queryKey: ["orders"] });
      toast(t("order.receipt_sent"), "success");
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

  const onFile = (file: File | undefined) => {
    if (!file) return;
    if (file.size > maxBytes) {
      haptic.error();
      toast(t("order.receipt_too_large"), "error");
      return;
    }
    upload.mutate(file);
  };

  return (
    <>
      {order.status === "rejected" && (
        <Card className="flex gap-3 border-danger/30 text-sm">
          <TriangleAlert className="size-5 shrink-0 text-danger" />
          <div>
            <p className="font-semibold text-danger">{t("order.receipt_rejected")}</p>
            {order.reject_reason && <p className="mt-1">{order.reject_reason}</p>}
          </div>
        </Card>
      )}
      <div
        className={clsx(
          "rounded-2xl px-4 py-3 text-center text-sm font-medium",
          left < 120 ? "bg-danger/12 text-danger" : "bg-warning/12 text-warning",
        )}
      >
        <Timer className="mr-1.5 inline size-4 align-[-3px]" />
        {t("order.expires_in", { time: clock(left) })}
      </div>
      {order.card ? (
        <CardBlock card={order.card} amount={f.money(order.total)} />
      ) : (
        <ErrorState error={new Error(t("order.no_card"))} />
      )}
      {config.data?.payment_instructions && (
        <Card className="text-sm leading-relaxed whitespace-pre-line text-muted">
          {config.data.payment_instructions}
        </Card>
      )}
      {order.status === "awaiting_payment" && (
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
      )}
      <label
        className={clsx(
          "relative flex h-[52px] w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-success px-5 text-base font-semibold text-white shadow-sm shadow-success/30 transition active:scale-[0.98]",
          (upload.isPending || left <= 0) && "pointer-events-none opacity-45",
        )}
      >
        <input
          type="file"
          accept={RECEIPT_TYPES}
          className="sr-only"
          disabled={upload.isPending || left <= 0}
          onChange={(e) => {
            onFile(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
        <Paperclip className="size-5" />
        {upload.isPending
          ? t("order.receipt_uploading")
          : order.status === "rejected"
            ? t("order.send_new_receipt")
            : t("order.send_receipt")}
      </label>
      <p className="text-center text-xs text-muted">{t("order.receipt_hint")}</p>
      <Button
        variant="danger"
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

function UnderReview({ order }: { order: Order }) {
  const { t } = useTranslation();
  const f = useFormat();
  return (
    <Card className="space-y-2 border-accent/30 text-center">
      <FileCheck2 className="mx-auto size-9 text-accent" />
      <p className="font-semibold">{t("order.under_review")}</p>
      <p className="text-sm text-muted">{t("order.under_review_hint", { id: order.public_id })}</p>
      {order.receipt && (
        <p className="text-xs text-muted">
          {t("order.receipt_sent_at", { time: f.dateTime(order.receipt.created_at) })}
        </p>
      )}
    </Card>
  );
}

function Preparing() {
  const { t } = useTranslation();
  return (
    <Card className="space-y-2 border-success/30 text-center">
      <Package className="mx-auto size-9 text-success" />
      <p className="font-semibold">{t("order.paid_title")}</p>
      <p className="text-sm text-muted">{t("order.preparing")}</p>
    </Card>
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
