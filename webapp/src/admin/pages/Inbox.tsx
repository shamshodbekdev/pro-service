import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import clsx from "clsx";
import { Check, CircleCheck, MessageCircle, SendHorizontal, Star, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { BrandLogo } from "@/components/brand";
import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Card,
  Empty,
  ErrorState,
  ListSkeleton,
  Spinner,
  Stars,
} from "@/components/ui";
import { useApiError } from "@/hooks/useApiError";
import { useFormat } from "@/hooks/useFormat";
import { confirm } from "@/lib/telegram";

import { adminApi, adminKeys } from "../api";
import { AdminHeader, Pager, Segmented } from "../common";
import { hasRole, useAdminRole, usePick } from "../hooks";

export interface StatusSearch {
  status?: string;
  page?: number;
}

export function ReviewsAdminPage({ search }: { search: StatusSearch }) {
  const { t } = useTranslation();
  const f = useFormat();
  const pick = usePick();
  const onError = useApiError();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const role = useAdminRole();
  const status = search.status ?? "pending";
  const query = { status: status === "all" ? undefined : status, page: search.page ?? 1 };
  const list = useQuery({
    queryKey: adminKeys.reviews(query),
    queryFn: () => adminApi.reviews(query),
    placeholderData: keepPreviousData,
  });
  const moderate = useMutation({
    mutationFn: ({ id, approve }: { id: number; approve: boolean }) =>
      adminApi.moderate(id, approve),
    onSuccess: () => void qc.invalidateQueries({ queryKey: adminKeys.all }),
    onError,
  });
  const go = (next: StatusSearch) =>
    void navigate({ to: "/admin/reviews", search: next, replace: true });

  return (
    <>
      <AdminHeader title={t("admin.nav.reviews")} />
      <Segmented
        value={status}
        onChange={(s) => go({ status: s })}
        options={(["pending", "approved", "rejected", "all"] as const).map((s) => ({
          value: s,
          label: s === "all" ? t("common.all") : t(`admin.review_status.${s}`),
        }))}
      />
      {list.isPending ? (
        <ListSkeleton rows={4} />
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      ) : list.data.items.length === 0 ? (
        <Empty icon={Star} title={t("admin.reviews.empty")} />
      ) : (
        <>
          <div className="grid gap-2 md:grid-cols-2">
            {list.data.items.map((r) => (
              <Card key={r.id} className="space-y-3">
                <div className="flex items-center gap-3">
                  <BrandLogo service={r.service} name={pick(r.product_name)} size="sm" />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-semibold">{pick(r.product_name)}</p>
                    <p className="truncate text-xs text-muted">
                      {r.user.name} · {f.date(r.created_at)}
                    </p>
                  </div>
                  <Stars value={r.rating} />
                </div>
                {r.text && <p className="text-sm whitespace-pre-wrap">{r.text}</p>}
                {r.status === "pending" && hasRole(role, "admin") ? (
                  <div className="grid grid-cols-2 gap-2">
                    <Button
                      size="sm"
                      variant="success"
                      icon={Check}
                      disabled={moderate.isPending}
                      onClick={() => moderate.mutate({ id: r.id, approve: true })}
                    >
                      {t("admin.reviews.approve")}
                    </Button>
                    <Button
                      size="sm"
                      variant="danger"
                      icon={X}
                      disabled={moderate.isPending}
                      onClick={() => moderate.mutate({ id: r.id, approve: false })}
                    >
                      {t("admin.reviews.reject")}
                    </Button>
                  </div>
                ) : (
                  <Badge
                    tone={
                      r.status === "approved"
                        ? "success"
                        : r.status === "rejected"
                          ? "danger"
                          : "warning"
                    }
                  >
                    {t(`admin.review_status.${r.status}`)}
                  </Badge>
                )}
              </Card>
            ))}
          </div>
          <Pager
            page={list.data.page}
            pages={list.data.pages}
            onPage={(page) => go({ status, page })}
          />
        </>
      )}
    </>
  );
}

export function TicketsPage({ search }: { search: StatusSearch }) {
  const { t } = useTranslation();
  const f = useFormat();
  const navigate = useNavigate();
  const status = search.status ?? "open";
  const query = { status: status === "all" ? undefined : status, page: search.page ?? 1 };
  const list = useQuery({
    queryKey: adminKeys.tickets(query),
    queryFn: () => adminApi.tickets(query),
    placeholderData: keepPreviousData,
    refetchInterval: 30_000,
  });
  const go = (next: StatusSearch) =>
    void navigate({ to: "/admin/tickets", search: next, replace: true });

  return (
    <>
      <AdminHeader title={t("admin.nav.tickets")} />
      <Segmented
        value={status}
        onChange={(s) => go({ status: s })}
        options={(["open", "answered", "closed", "all"] as const).map((s) => ({
          value: s,
          label: s === "all" ? t("common.all") : t(`admin.ticket_status.${s}`),
        }))}
      />
      {list.isPending ? (
        <ListSkeleton rows={4} />
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      ) : list.data.items.length === 0 ? (
        <Empty icon={MessageCircle} title={t("admin.tickets.empty")} />
      ) : (
        <>
          <div className="space-y-2">
            {list.data.items.map((tk) => (
              <Link
                key={tk.id}
                to="/admin/tickets/$ticketId"
                params={{ ticketId: String(tk.id) }}
                className="flex items-center gap-3 rounded-card border border-line bg-surface p-3 shadow-card active:scale-[0.99]"
              >
                <span
                  className={clsx(
                    "grid size-10 shrink-0 place-items-center rounded-xl",
                    tk.status === "open" ? "bg-warning/14 text-warning" : "bg-surface-2 text-muted",
                  )}
                >
                  <MessageCircle className="size-5" />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold">
                    #{tk.id} · {tk.user.name}
                  </p>
                  <p className="truncate text-xs text-muted">{tk.subject || "—"}</p>
                </div>
                <div className="shrink-0 text-right">
                  <p className="text-xs text-muted">{f.dateTime(tk.last_message_at)}</p>
                  <Badge
                    tone={
                      tk.status === "open"
                        ? "warning"
                        : tk.status === "answered"
                          ? "success"
                          : "neutral"
                    }
                  >
                    {t(`admin.ticket_status.${tk.status}`)}
                  </Badge>
                </div>
              </Link>
            ))}
          </div>
          <Pager
            page={list.data.page}
            pages={list.data.pages}
            onPage={(page) => go({ status, page })}
          />
        </>
      )}
    </>
  );
}

export function TicketChatPage({ ticketId }: { ticketId: number }) {
  const { t } = useTranslation();
  const f = useFormat();
  const toast = useToast();
  const onError = useApiError();
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const messages = useQuery({
    queryKey: adminKeys.ticket(ticketId),
    queryFn: () => adminApi.ticketMessages(ticketId),
    refetchInterval: 15_000,
  });
  useEffect(() => end.current?.scrollIntoView({ block: "end" }), [messages.data?.length]);
  const reply = useMutation({
    mutationFn: () => adminApi.reply(ticketId, text.trim()),
    onSuccess: (r) => {
      qc.setQueryData(adminKeys.ticket(ticketId), r.messages);
      void qc.invalidateQueries({ queryKey: ["admin", "tickets"] });
      setText("");
      if (!r.delivered) toast(t("admin.tickets.not_delivered"), "error");
    },
    onError,
  });
  const close = useMutation({
    mutationFn: () => adminApi.closeTicket(ticketId),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: adminKeys.all });
      toast(t("admin.tickets.closed"), "success");
    },
    onError,
  });

  return (
    <div className="pb-24">
      <AdminHeader
        title={`#${ticketId}`}
        action={
          <Button
            size="sm"
            variant="danger"
            icon={CircleCheck}
            loading={close.isPending}
            onClick={async () => {
              if (await confirm(t("admin.tickets.close_confirm"))) close.mutate();
            }}
          >
            {t("admin.tickets.close")}
          </Button>
        }
      />
      {messages.isPending ? (
        <div className="grid place-items-center py-10 text-accent">
          <Spinner />
        </div>
      ) : messages.isError ? (
        <ErrorState error={messages.error} onRetry={() => void messages.refetch()} />
      ) : (
        <div className="space-y-2">
          {messages.data.map((m) => (
            <div
              key={m.id}
              className={clsx("flex", m.sender === "admin" ? "justify-end" : "justify-start")}
            >
              <div
                className={clsx(
                  "max-w-[82%] rounded-2xl px-3.5 py-2 text-[15px]",
                  m.sender === "admin"
                    ? "rounded-br-md bg-accent text-white"
                    : "rounded-bl-md border border-line bg-surface",
                )}
              >
                <p className="whitespace-pre-wrap">
                  {m.text ?? (m.has_media ? t("support.attachment") : "")}
                </p>
                <p
                  className={clsx(
                    "mt-0.5 text-right text-[11px]",
                    m.sender === "admin" ? "text-white/75" : "text-muted",
                  )}
                >
                  {f.dateTime(m.created_at)}
                </p>
              </div>
            </div>
          ))}
          <div ref={end} />
        </div>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (text.trim()) reply.mutate();
        }}
        className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-surface/95 px-4 pt-3 pb-safe backdrop-blur-xl lg:left-64"
      >
        <div className="mx-auto flex max-w-5xl gap-2">
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            maxLength={4000}
            placeholder={t("support.placeholder")}
            className="h-12 min-w-0 flex-1 rounded-2xl border border-line bg-surface px-4 outline-none focus:border-accent"
          />
          <Button
            type="submit"
            size="lg"
            className="w-12 shrink-0 px-0"
            disabled={!text.trim()}
            loading={reply.isPending}
            aria-label={t("common.send")}
          >
            <SendHorizontal className="size-5" />
          </Button>
        </div>
      </form>
    </div>
  );
}
