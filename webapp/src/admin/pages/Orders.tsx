import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import {
  Ban,
  PackageCheck,
  Receipt,
  RefreshCw,
  RotateCcw,
  Search,
  StickyNote,
  TriangleAlert,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { BrandLogo } from "@/components/brand";
import { useToast } from "@/components/toast";
import { Button, Card, Empty, ErrorState, ListSkeleton, Row, Sheet } from "@/components/ui";
import { useApiError } from "@/hooks/useApiError";
import { useFormat } from "@/hooks/useFormat";
import { confirm } from "@/lib/telegram";

import { ApiError } from "@/lib/api";

import { adminApi, adminKeys, type AdminOrder } from "../api";
import { AdminHeader, Field, OrderStatusBadge, Pager, Segmented, TextArea } from "../common";
import { hasRole, useAdminRole, usePick } from "../hooks";
import { ReceiptList } from "./Payments";

const STATUSES = [
  "",
  "pending_review",
  "needs_attention",
  "paid",
  "delivering",
  "delivered",
  "awaiting_payment",
  "rejected",
  "refunded",
  "cancelled",
  "expired",
] as const;

export interface OrdersSearch {
  status?: string;
  q?: string;
  page?: number;
}

export function OrdersPage({ search }: { search: OrdersSearch }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [value, setValue] = useState(search.q ?? "");
  const query = { status: search.status, q: search.q, page: search.page ?? 1 };
  const list = useQuery({
    queryKey: adminKeys.orders(query),
    queryFn: () => adminApi.orders(query),
    placeholderData: keepPreviousData,
  });
  const go = (next: OrdersSearch) =>
    void navigate({ to: "/admin/orders", search: next, replace: true });

  useEffect(() => {
    const id = window.setTimeout(() => {
      const q = value.trim() || undefined;
      if (q !== search.q) go({ status: search.status, q });
    }, 350);
    return () => window.clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);

  return (
    <>
      <AdminHeader
        title={t("admin.nav.orders")}
        subtitle={list.data ? t("admin.total_n", { count: list.data.total }) : undefined}
      />
      <div className="mb-3 flex h-11 items-center gap-2 rounded-xl border border-line bg-surface px-3 focus-within:border-accent">
        <Search className="size-[18px] text-muted" />
        <input
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder={t("admin.orders.search")}
          className="h-full min-w-0 flex-1 bg-transparent outline-none placeholder:text-muted"
        />
      </div>
      <Segmented
        value={search.status ?? ""}
        onChange={(s) => go({ status: s || undefined, q: search.q })}
        options={STATUSES.map((s) => ({
          value: s,
          label: s ? t(`admin.order_status.${s}`) : t("common.all"),
        }))}
      />
      {list.isPending ? (
        <ListSkeleton rows={6} />
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      ) : list.data.items.length === 0 ? (
        <Empty icon={Receipt} title={t("admin.orders.empty")} />
      ) : (
        <>
          <div className="space-y-2">
            {list.data.items.map((o) => (
              <OrderRow key={o.id} order={o} />
            ))}
          </div>
          <Pager
            page={list.data.page}
            pages={list.data.pages}
            onPage={(page) => go({ ...search, page })}
          />
        </>
      )}
    </>
  );
}

export function OrderRow({ order: o }: { order: AdminOrder }) {
  const f = useFormat();
  const pick = usePick();
  return (
    <Link
      to="/admin/orders/$orderId"
      params={{ orderId: String(o.id) }}
      className="flex items-center gap-3 rounded-card border border-line bg-surface p-3 shadow-card active:scale-[0.99]"
    >
      <BrandLogo service={o.service} name={pick(o.product_name)} size="sm" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-semibold">{pick(o.product_name)}</p>
        <p className="truncate text-xs text-muted">
          {o.public_id} · {o.user.name} · {f.dateTime(o.created_at)}
        </p>
      </div>
      <div className="shrink-0 text-right">
        <p className="text-sm font-bold whitespace-nowrap tabular-nums">{f.money(o.total)}</p>
        <OrderStatusBadge status={o.status} />
      </div>
    </Link>
  );
}

export function OrderDetailPage({ orderId }: { orderId: number }) {
  const { t } = useTranslation();
  const f = useFormat();
  const pick = usePick();
  const toast = useToast();
  const onError = useApiError();
  const qc = useQueryClient();
  const role = useAdminRole();
  const canAct = hasRole(role, "admin");
  const q = useQuery({
    queryKey: adminKeys.order(orderId),
    queryFn: () => adminApi.order(orderId),
  });
  const [sheet, setSheet] = useState<"deliver" | "refund" | "note" | null>(null);
  const [text, setText] = useState("");

  const done = () => {
    void qc.invalidateQueries({ queryKey: adminKeys.all });
    setSheet(null);
    setText("");
    toast(t("admin.saved"), "success");
  };
  const cancel = useMutation({
    mutationFn: () => adminApi.cancelOrder(orderId),
    onSuccess: done,
    onError,
  });
  const refund = useMutation({
    mutationFn: () => adminApi.refundOrder(orderId, text.trim() || null),
    onSuccess: done,
    onError,
  });
  const deliver = useMutation({
    mutationFn: () => adminApi.deliverOrder(orderId, text),
    onSuccess: done,
    onError,
  });
  const note = useMutation({
    mutationFn: () => adminApi.noteOrder(orderId, text),
    onSuccess: done,
    onError,
  });
  const retry = useMutation({
    mutationFn: (force: boolean) => adminApi.retryDelivery(orderId, force),
    onSuccess: done,
    onError: async (e, force) => {
      // Bitrefill may already have the purchase: re-buy only after an explicit confirmation.
      if (!force && e instanceof ApiError && e.code === "purchase_uncertain") {
        if (await confirm(t("admin.orders.retry_force_confirm"))) retry.mutate(true);
        return;
      }
      onError(e);
    },
  });

  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (q.isPending) return <ListSkeleton rows={3} />;
  const o = q.data;

  return (
    <div className="space-y-4">
      <AdminHeader
        title={o.public_id}
        subtitle={f.dateTime(o.created_at)}
        action={<OrderStatusBadge status={o.status} />}
      />
      <Card className="flex items-center gap-3">
        <BrandLogo service={o.service} name={pick(o.product_name)} />
        <div className="min-w-0">
          <p className="font-semibold">{pick(o.product_name)}</p>
          <p className="text-xs text-muted">
            {o.is_renewal ? t("admin.orders.renewal") : t("admin.orders.new")}
            {o.auto_renew && ` · ${t("admin.orders.auto_renew")}`}
          </p>
        </div>
      </Card>
      {o.status === "needs_attention" && (
        <Card className="flex gap-3 border-warning/40">
          <TriangleAlert className="size-5 shrink-0 text-warning" />
          <div className="text-sm">
            <p className="font-semibold">{t("admin.orders.attention")}</p>
            <p className="text-muted">
              {o.attention_reason
                ? t(`admin.attention_reason.${o.attention_reason}`, {
                    defaultValue: o.attention_reason,
                  })
                : "—"}
            </p>
          </div>
        </Card>
      )}
      {o.reject_reason && o.status === "rejected" && (
        <Card className="text-sm">
          <p className="font-semibold">{t("admin.payments.reject_reason")}</p>
          <p className="text-muted">{o.reject_reason}</p>
        </Card>
      )}
      <Card>
        <Row
          label={t("admin.orders.customer")}
          value={
            <Link
              to="/admin/users/$userId"
              params={{ userId: String(o.user.id) }}
              className="text-accent"
            >
              {o.user.name}
            </Link>
          }
        />
        <Row label="ID" value={<span className="tabular-nums">{o.user.id}</span>} />
        {o.user.username && <Row label="Username" value={`@${o.user.username}`} />}
        {o.user.phone && <Row label={t("admin.users.phone")} value={o.user.phone} />}
      </Card>
      <Card>
        <Row label={t("admin.orders.price")} value={f.money(o.price)} />
        {o.discount > 0 && (
          <Row label={t("admin.orders.discount")} value={`− ${f.money(o.discount)}`} />
        )}
        <Row label={t("admin.orders.total")} value={f.money(o.total)} strong />
        <Row
          label={t("admin.orders.method")}
          value={
            o.payment_method === "card" && o.card_last4
              ? `${t("admin.payments.card")} ··${o.card_last4}`
              : (o.payment_method ?? "—")
          }
        />
        <Row
          label={t("admin.products.delivery_type")}
          value={t(`admin.delivery.${o.delivery_type}`)}
        />
        {o.paid_at && <Row label={t("admin.orders.paid_at")} value={f.dateTime(o.paid_at)} />}
        {o.delivered_at && (
          <Row label={t("admin.orders.delivered_at")} value={f.dateTime(o.delivered_at)} />
        )}
        {o.refunded_at && (
          <Row label={t("admin.orders.refunded_at")} value={f.dateTime(o.refunded_at)} />
        )}
      </Card>
      {o.payments.length > 0 && (
        <Card>
          <p className="mb-2 text-sm font-semibold">{t("admin.orders.payments")}</p>
          {o.payments.map((p) => (
            <Row
              key={p.id}
              label={`${p.provider} · ${p.method}`}
              value={`${p.status} · ${f.money(p.amount)}`}
            />
          ))}
        </Card>
      )}
      {o.receipts.length > 0 && <ReceiptList receipts={o.receipts} />}
      {o.purchase && (
        <Card>
          <p className="mb-2 text-sm font-semibold">Bitrefill</p>
          <Row label={t("admin.orders.purchase_status")} value={o.purchase.status} />
          <Row label="Invoice" value={o.purchase.invoice_id ?? "—"} />
          {o.purchase.invoice_status && (
            <Row label={t("admin.orders.invoice_status")} value={o.purchase.invoice_status} />
          )}
          <Row label={t("admin.orders.attempts")} value={o.purchase.attempts} />
          {o.purchase.last_error && (
            <p className="mt-2 text-xs break-words text-muted">{o.purchase.last_error}</p>
          )}
        </Card>
      )}
      {o.admin_note && (
        <Card>
          <p className="mb-1 text-sm font-semibold">{t("admin.orders.note")}</p>
          <p className="text-sm whitespace-pre-wrap">{o.admin_note}</p>
        </Card>
      )}

      <div className="grid gap-2 sm:grid-cols-2">
        {canAct && o.status === "needs_attention" && o.delivery_type !== "manual" && (
          <Button
            variant="primary"
            icon={RefreshCw}
            block
            loading={retry.isPending}
            onClick={() => retry.mutate(false)}
          >
            {t("admin.orders.retry")}
          </Button>
        )}
        {canAct && (o.status === "paid" || o.status === "needs_attention") && (
          <Button variant="success" icon={PackageCheck} block onClick={() => setSheet("deliver")}>
            {t("admin.orders.deliver")}
          </Button>
        )}
        {canAct && (o.status === "awaiting_payment" || o.status === "rejected") && (
          <Button
            variant="danger"
            icon={Ban}
            block
            loading={cancel.isPending}
            onClick={async () => {
              if (await confirm(t("admin.orders.cancel_confirm"))) cancel.mutate();
            }}
          >
            {t("admin.orders.cancel")}
          </Button>
        )}
        {canAct &&
          (o.status === "paid" || o.status === "delivered" || o.status === "needs_attention") && (
            <Button variant="danger" icon={RotateCcw} block onClick={() => setSheet("refund")}>
              {t("admin.orders.refund")}
            </Button>
          )}
        <Button
          variant="secondary"
          icon={StickyNote}
          block
          onClick={() => {
            setText(o.admin_note ?? "");
            setSheet("note");
          }}
        >
          {t("admin.orders.edit_note")}
        </Button>
      </div>

      <Sheet
        open={sheet !== null}
        onClose={() => setSheet(null)}
        title={sheet ? t(`admin.orders.sheet_${sheet}`) : ""}
      >
        <div className="space-y-4">
          <Field
            label={sheet === "deliver" ? t("admin.orders.credentials") : t("admin.orders.note")}
            hint={
              sheet === "deliver"
                ? t("admin.orders.credentials_hint")
                : sheet === "refund"
                  ? t("admin.orders.refund_hint")
                  : undefined
            }
          >
            <TextArea rows={4} value={text} onChange={(e) => setText(e.target.value)} />
          </Field>
          <Button
            block
            size="lg"
            variant={sheet === "refund" ? "danger" : sheet === "deliver" ? "success" : "primary"}
            disabled={sheet === "deliver" && !text.trim()}
            loading={deliver.isPending || refund.isPending || note.isPending}
            onClick={() =>
              sheet === "deliver"
                ? deliver.mutate()
                : sheet === "refund"
                  ? refund.mutate()
                  : note.mutate()
            }
          >
            {t(
              sheet === "deliver"
                ? "admin.orders.deliver"
                : sheet === "refund"
                  ? "admin.orders.refund"
                  : "admin.save",
            )}
          </Button>
        </div>
      </Sheet>
    </div>
  );
}
