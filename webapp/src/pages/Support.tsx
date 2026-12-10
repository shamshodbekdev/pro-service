import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { SendHorizontal } from "lucide-react";
import { PageHeader } from "@/components/Layout";
import { Badge, Button, ErrorState, ListSkeleton } from "@/components/ui";
import { keys } from "@/hooks/queries";
import { useApiError } from "@/hooks/useApiError";
import { useFormat } from "@/hooks/useFormat";
import { api } from "@/lib/api";

export function SupportPage() {
  const { t } = useTranslation();
  const f = useFormat();
  const qc = useQueryClient();
  const onError = useApiError();
  const [text, setText] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const tickets = useQuery({ queryKey: keys.tickets, queryFn: api.tickets });
  const current = tickets.data?.find((tk) => tk.status !== "closed") ?? tickets.data?.[0];
  const messages = useQuery({
    queryKey: keys.ticketMessages(current?.id ?? 0),
    queryFn: () => api.ticketMessages(current?.id ?? 0),
    enabled: current !== undefined,
    refetchInterval: 10_000,
  });
  const send = useMutation({
    mutationFn: () => api.sendTicketMessage(text.trim()),
    onSuccess: () => {
      setText("");
      void qc.invalidateQueries({ queryKey: keys.tickets });
      void qc.invalidateQueries({ queryKey: ["ticket-messages"] });
    },
    onError,
  });

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.data?.length]);

  return (
    <div className="flex min-h-[calc(100vh-6rem)] flex-col">
      <PageHeader title={t("support.title")} subtitle={t("support.hint")} />
      {current && (
        <div className="mb-3">
          <Badge tone={current.status === "answered" ? "success" : "neutral"}>
            #{current.id} · {t(`support.status.${current.status}`)}
          </Badge>
        </div>
      )}
      <div className="flex-1 space-y-2 pb-28">
        {tickets.isError ? (
          <ErrorState error={tickets.error} onRetry={() => void tickets.refetch()} />
        ) : tickets.isPending || (current && messages.isPending) ? (
          <ListSkeleton rows={3} />
        ) : (
          messages.data?.map((m) => (
            <div
              key={m.id}
              className={clsx("flex", m.sender === "user" ? "justify-end" : "justify-start")}
            >
              <div
                className={clsx(
                  "max-w-[80%] rounded-2xl px-3.5 py-2.5 text-[15px]",
                  m.sender === "user"
                    ? "rounded-br-md gradient-accent text-white"
                    : "rounded-bl-md border border-line bg-surface",
                )}
              >
                {m.sender === "admin" && (
                  <p className="mb-0.5 text-xs font-semibold text-accent-2">{t("support.admin")}</p>
                )}
                <p className="whitespace-pre-wrap">
                  {m.text ?? (m.has_media ? t("support.attachment") : "")}
                </p>
                <p
                  className={clsx(
                    "mt-1 text-right text-[10px]",
                    m.sender === "user" ? "text-white/70" : "text-muted",
                  )}
                >
                  {f.dateTime(m.created_at)}
                </p>
              </div>
            </div>
          ))
        )}
        <div ref={bottom} />
      </div>
      <div className="fixed inset-x-0 bottom-0 border-t border-line bg-surface/95 px-4 pt-3 pb-safe backdrop-blur-xl">
        <form
          className="mx-auto flex max-w-xl gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (text.trim()) send.mutate();
          }}
        >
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
            loading={send.isPending}
            aria-label={t("common.send")}
          >
            <SendHorizontal className="size-5" />
          </Button>
        </form>
      </div>
    </div>
  );
}
