import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import clsx from "clsx";
import { Check, Download, FileText, Inbox, Search, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Card,
  Empty,
  ErrorState,
  ListSkeleton,
  Sheet,
  Skeleton,
} from "@/components/ui";
import { useApiError } from "@/hooks/useApiError";
import { useFormat } from "@/hooks/useFormat";
import { haptic } from "@/lib/telegram";

import {
  adminApi,
  adminKeys,
  type AdminOrder,
  type AdminReceipt,
  type PaymentQueueItem,
  type ReviewDecision,
} from "../api";
import { AdminHeader, Field, OrderStatusBadge, Pager, Segmented, TextArea } from "../common";
import { hasRole, useAdminRole, usePick } from "../hooks";

const FILTERS = ["pending", "approved", "rejected", "history"] as const;
const REJECT_REASONS = ["amount", "unreadable", "not_received", "duplicate"] as const;

export interface PaymentsSearch {
  status?: string;
  q?: string;
  page?: number;
}

/** The receipt image (or a PDF link), fetched with the admin's auth header. */
export function ReceiptPreview({
  receipt,
  compact = false,
}: {
  receipt: AdminReceipt;
  compact?: boolean;
}) {
  const { t } = useTranslation();
  const [zoom, setZoom] = useState(false);
  const file = useQuery({
    queryKey: ["admin", "receipt-file", receipt.id],
    queryFn: () => adminApi.receiptFile(receipt.id),
    enabled: receipt.has_file,
    staleTime: Infinity,
    gcTime: 5 * 60_000,
  });
  const url = useMemo(() => (file.data ? URL.createObjectURL(file.data) : null), [file.data]);
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );

  if (!receipt.has_file) return <p className="text-sm text-muted">{t("admin.payments.no_file")}</p>;
  if (file.isPending) return <Skeleton className={compact ? "h-40" : "h-72"} />;
  if (file.isError) return <ErrorState error={file.error} onRetry={() => void file.refetch()} />;
  const isPdf = file.data.type === "application/pdf";
  if (isPdf || !url)
    return (
      <a
        href={url ?? undefined}
        download={receipt.file_name ?? `receipt-${receipt.id}.pdf`}
        target="_blank"
        rel="noreferrer"
        className="flex items-center gap-3 rounded-xl border border-line bg-surface-2 p-3 text-sm"
      >
        <FileText className="size-6 text-accent" />
        <span className="min-w-0 flex-1 truncate">{receipt.file_name ?? "PDF"}</span>
        <Download className="size-5 text-muted" />
      </a>
    );
  return (
    <>
      <button
        onClick={() => setZoom(true)}
        className="block w-full"
        aria-label={t("admin.payments.zoom")}
      >
        <img
          src={url}
          alt={t("admin.payments.receipt")}
          className={clsx(
            "w-full rounded-xl border border-line bg-surface-2 object-contain",
            compact ? "max-h-56" : "max-h-[60vh]",
          )}
        />
      </button>
      {zoom && (
        <div
          className="fixed inset-0 z-[60] grid place-items-center bg-black/90 p-3"
          onClick={() => setZoom(false)}
          role="dialog"
        >
          <img src={url} alt="" className="max-h-full max-w-full object-contain" />
        </div>
      )}
    </>
  );
}

const RECEIPT_TONES = {
  pending: "warning",
  approved: "success",
  rejected: "danger",
  superseded: "neutral",
} as const;

export function ReceiptList({ receipts }: { receipts: AdminReceipt[] }) {
  const { t } = useTranslation();
  const f = useFormat();
  return (
    <Card className="space-y-4">
      <p className="text-sm font-semibold">{t("admin.payments.receipts")}</p>
      {receipts.map((r) => (
        <div key={r.id} className="space-y-2">
          <div className="flex items-center justify-between text-xs text-muted">
            <span>{f.dateTime(r.created_at)}</span>
            <Badge tone={RECEIPT_TONES[r.status]}>{t(`admin.payments.status.${r.status}`)}</Badge>
          </div>
          <ReceiptPreview receipt={r} compact />
          {r.reject_reason && <p className="text-sm text-danger">{r.reject_reason}</p>}
        </div>
      ))}
    </Card>
  );
}

function useReview(onDone?: () => void) {
  const { t } = useTranslation();
  const toast = useToast();
  const qc = useQueryClient();
  const onError = useApiError();
  const settle = (d: ReviewDecision, ok: string) => {
    void qc.invalidateQueries({ queryKey: adminKeys.all });
    if (d.handled) {
      haptic.success();
      toast(ok, "success");
    } else {
      haptic.warn();
      toast(
        t("admin.payments.already", {
          name: d.reviewer_name ?? "—",
          status: t(`admin.order_status.${d.order.status}`),
        }),
        "info",
      );
    }
    onDone?.();
  };
  const approve = useMutation({
    mutationFn: (orderId: number) => adminApi.approve(orderId),
    onSuccess: (d) => settle(d, t("admin.payments.approved_ok", { id: d.order.public_id })),
    onError,
  });
  const reject = useMutation({
    mutationFn: ({ orderId, reason }: { orderId: number; reason: string }) =>
      adminApi.reject(orderId, reason),
    onSuccess: (d) => settle(d, t("admin.payments.rejected_ok", { id: d.order.public_id })),
    onError,
  });
  return { approve, reject };
}

function RejectSheet({ order, onClose }: { order: AdminOrder | null; onClose: () => void }) {
  const { t, i18n } = useTranslation();
  const [custom, setCustom] = useState("");
  const { reject } = useReview(() => {
    setCustom("");
    onClose();
  });
  // Quick reasons go to the customer in the customer's language.
  const tc = i18n.getFixedT(order?.user.language ?? i18n.language);
  return (
    <Sheet open={order !== null} onClose={onClose} title={t("admin.payments.reject_title")}>
      {order && (
        <div className="space-y-3">
          {REJECT_REASONS.map((key) => (
            <Button
              key={key}
              variant="secondary"
              block
              disabled={reject.isPending}
              onClick={() =>
                reject.mutate({ orderId: order.id, reason: tc(`admin.reject_reason.${key}`) })
              }
            >
              {t(`admin.reject_reason.${key}`)}
            </Button>
          ))}
          <Field label={t("admin.payments.custom_reason")} hint={t("admin.payments.custom_hint")}>
            <TextArea
              rows={3}
              maxLength={500}
              value={custom}
              onChange={(e) => setCustom(e.target.value)}
            />
          </Field>
          <Button
            variant="danger"
            block
            size="lg"
            icon={X}
            disabled={!custom.trim()}
            loading={reject.isPending}
            onClick={() => reject.mutate({ orderId: order.id, reason: custom.trim() })}
          >
            {t("admin.payments.reject")}
          </Button>
        </div>
      )}
    </Sheet>
  );
}

function QueueItem({
  item,
  onReject,
}: {
  item: PaymentQueueItem;
  onReject: (o: AdminOrder) => void;
}) {
  const { t } = useTranslation();
  const f = useFormat();
  const pick = usePick();
  const role = useAdminRole();
  const { approve } = useReview();
  const { receipt: r, order: o } = item;
  const pending = r.status === "pending" && o.status === "pending_review";
  return (
    <Card className="space-y-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <Link
            to="/admin/orders/$orderId"
            params={{ orderId: String(o.id) }}
            className="font-bold text-accent"
          >
            {o.public_id}
          </Link>
          <p className="truncate text-sm">{pick(o.product_name)}</p>
          <p className="truncate text-xs text-muted">
            {o.user.name}
            {o.user.username ? ` · @${o.user.username}` : ""} · {f.dateTime(r.created_at)}
          </p>
        </div>
        <div className="shrink-0 text-right">
          <p className="text-lg font-extrabold tabular-nums">{f.money(o.total)}</p>
          {o.card_last4 && (
            <p className="text-xs text-muted">
              {t("admin.payments.card")} ··{o.card_last4}
            </p>
          )}
        </div>
      </div>
      <ReceiptPreview receipt={r} />
      {pending && hasRole(role, "admin") ? (
        <div className="grid grid-cols-2 gap-2">
          <Button
            variant="success"
            icon={Check}
            loading={approve.isPending}
            onClick={() => approve.mutate(o.id)}
          >
            {t("admin.payments.approve")}
          </Button>
          <Button variant="danger" icon={X} onClick={() => onReject(o)}>
            {t("admin.payments.reject")}
          </Button>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <Badge tone={RECEIPT_TONES[r.status]}>{t(`admin.payments.status.${r.status}`)}</Badge>
          <OrderStatusBadge status={o.status} />
          {r.reject_reason && <span className="text-muted">{r.reject_reason}</span>}
        </div>
      )}
    </Card>
  );
}

export function PaymentsPage({ search }: { search: PaymentsSearch }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [value, setValue] = useState(search.q ?? "");
  const [rejecting, setRejecting] = useState<AdminOrder | null>(null);
  const status = search.status ?? "pending";
  const query = { status, q: search.q, page: search.page ?? 1 };
  const list = useQuery({
    queryKey: adminKeys.payments(query),
    queryFn: () => adminApi.payments(query),
    placeholderData: keepPreviousData,
    refetchInterval: status === "pending" ? 15_000 : false,
  });
  const go = (next: PaymentsSearch) =>
    void navigate({ to: "/admin/payments", search: next, replace: true });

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
        title={t("admin.nav.payments")}
        subtitle={list.data ? t("admin.total_n", { count: list.data.total }) : undefined}
      />
      <div className="mb-3 flex h-11 items-center gap-2 rounded-xl border border-line bg-surface px-3 focus-within:border-accent">
        <Search className="size-[18px] text-muted" />
        <input
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder={t("admin.payments.search")}
          inputMode="numeric"
          className="h-full min-w-0 flex-1 bg-transparent outline-none placeholder:text-muted"
        />
      </div>
      <Segmented
        value={status}
        onChange={(s) => go({ status: s, q: search.q })}
        options={FILTERS.map((s) => ({ value: s, label: t(`admin.payments.filter.${s}`) }))}
      />
      {list.isPending ? (
        <ListSkeleton rows={3} />
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      ) : list.data.items.length === 0 ? (
        <Empty
          icon={Inbox}
          title={
            status === "pending" ? t("admin.payments.empty") : t("admin.payments.empty_history")
          }
        />
      ) : (
        <>
          <div className="space-y-3">
            {list.data.items.map((item) => (
              <QueueItem key={item.receipt.id} item={item} onReject={setRejecting} />
            ))}
          </div>
          <Pager
            page={list.data.page}
            pages={list.data.pages}
            onPage={(page) => go({ ...search, page })}
          />
        </>
      )}
      <RejectSheet order={rejecting} onClose={() => setRejecting(null)} />
    </>
  );
}
