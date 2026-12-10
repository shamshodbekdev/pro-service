import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, Megaphone, Plus, Send, Trash2, Users } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { Badge, Button, Card, Empty, Progress, SectionTitle } from "@/components/ui";
import { useApiError } from "@/hooks/useApiError";
import { useFormat } from "@/hooks/useFormat";
import { confirm } from "@/lib/telegram";

import { adminApi, adminKeys, type Audience, type Broadcast } from "../api";
import { AdminHeader, Field, Segmented, TextArea, TextInput } from "../common";

export function BroadcastPage() {
  const { t } = useTranslation();
  const f = useFormat();
  const toast = useToast();
  const onError = useApiError();
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const [audience, setAudience] = useState<Audience>("all");
  const [language, setLanguage] = useState("uz");
  const [buttons, setButtons] = useState<{ text: string; url: string }[]>([]);
  const lang = audience === "language" ? language : null;
  const size = useQuery({
    queryKey: ["admin", "audience", audience, lang],
    queryFn: () => adminApi.audience(audience, lang),
  });
  const history = useQuery({
    queryKey: adminKeys.broadcasts,
    queryFn: adminApi.broadcasts,
    refetchInterval: (q) =>
      q.state.data?.some((b) => b.status === "running" || b.status === "scheduled") ? 3000 : false,
  });
  const create = useMutation({
    mutationFn: () =>
      adminApi.createBroadcast({
        text,
        audience,
        language: lang,
        buttons: buttons.filter((b) => b.text && b.url),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: adminKeys.broadcasts });
      setText("");
      setButtons([]);
      toast(t("admin.broadcast.queued"), "success");
    },
    onError,
  });
  const cancel = useMutation({
    mutationFn: (id: number) => adminApi.cancelBroadcast(id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: adminKeys.broadcasts }),
    onError,
  });
  const buttonsValid = buttons.every(
    (b) => (!b.text && !b.url) || (b.text && b.url.startsWith("https://")),
  );

  return (
    <div className="space-y-6">
      <AdminHeader title={t("admin.nav.broadcast")} subtitle={t("admin.broadcast.hint")} />
      <Card className="space-y-4">
        <Field label={t("admin.broadcast.audience")}>
          <Segmented
            value={audience}
            onChange={setAudience}
            options={(["all", "buyers", "non_buyers", "language"] as const).map((a) => ({
              value: a,
              label: t(`admin.audience.${a}`),
            }))}
          />
        </Field>
        {audience === "language" && (
          <Segmented
            value={language}
            onChange={setLanguage}
            options={["uz", "ru", "en"].map((l) => ({ value: l, label: l.toUpperCase() }))}
          />
        )}
        <p className="flex items-center gap-2 text-sm text-muted">
          <Users className="size-4" />
          {t("admin.broadcast.recipients", { count: size.data?.total ?? 0 })}
        </p>
        <Field label={t("admin.broadcast.text")} hint={t("admin.broadcast.html_hint")}>
          <TextArea
            rows={6}
            maxLength={4000}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
        </Field>
        <div className="space-y-2">
          <p className="text-sm font-semibold">{t("admin.broadcast.buttons")}</p>
          {buttons.map((b, i) => (
            <div key={i} className="flex gap-2">
              <TextInput
                placeholder={t("admin.broadcast.button_text")}
                value={b.text}
                maxLength={64}
                onChange={(e) =>
                  setButtons(buttons.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))
                }
              />
              <TextInput
                placeholder="https://"
                value={b.url}
                onChange={(e) =>
                  setButtons(
                    buttons.map((x, j) => (j === i ? { ...x, url: e.target.value.trim() } : x)),
                  )
                }
              />
              <button
                aria-label={t("admin.delete")}
                onClick={() => setButtons(buttons.filter((_, j) => j !== i))}
                className="grid size-11 shrink-0 place-items-center rounded-xl text-danger active:bg-danger/10"
              >
                <Trash2 className="size-[18px]" />
              </button>
            </div>
          ))}
          {buttons.length < 3 && (
            <Button
              size="sm"
              variant="ghost"
              icon={Plus}
              onClick={() => setButtons([...buttons, { text: "", url: "" }])}
            >
              {t("admin.broadcast.add_button")}
            </Button>
          )}
        </div>
        <Button
          size="lg"
          variant="success"
          block
          icon={Send}
          disabled={!text.trim() || !buttonsValid || !size.data?.total}
          loading={create.isPending}
          onClick={async () => {
            if (await confirm(t("admin.broadcast.confirm", { count: size.data?.total ?? 0 })))
              create.mutate();
          }}
        >
          {t("admin.broadcast.send")}
        </Button>
      </Card>

      <section>
        <SectionTitle>{t("admin.broadcast.history")}</SectionTitle>
        {history.data && history.data.length === 0 ? (
          <Empty icon={Megaphone} title={t("admin.broadcast.empty")} />
        ) : (
          <div className="space-y-2">
            {history.data?.map((b) => (
              <BroadcastCard
                key={b.id}
                item={b}
                date={f.dateTime(b.created_at)}
                onCancel={() => cancel.mutate(b.id)}
              />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function BroadcastCard({
  item: b,
  date,
  onCancel,
}: {
  item: Broadcast;
  date: string;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const done = b.sent + b.blocked + b.failed;
  const live = b.status === "running" || b.status === "scheduled";
  return (
    <Card className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs text-muted">
          #{b.id} · {date} · {t(`admin.audience.${b.audience}`)}
          {b.language && ` (${b.language.toUpperCase()})`}
        </p>
        <Badge
          tone={
            b.status === "done"
              ? "success"
              : live
                ? "accent"
                : b.status === "cancelled"
                  ? "neutral"
                  : "danger"
          }
        >
          {t(`admin.broadcast_status.${b.status}`)}
        </Badge>
      </div>
      <p className="line-clamp-3 text-sm whitespace-pre-wrap">{b.text.replace(/<[^>]+>/g, "")}</p>
      <Progress value={b.total ? done / b.total : 0} />
      <div className="flex items-center justify-between gap-2 text-xs text-muted tabular-nums">
        <span>
          {t("admin.broadcast.stats", {
            sent: b.sent,
            total: b.total,
            blocked: b.blocked,
            failed: b.failed,
          })}
        </span>
        {live && (
          <Button size="sm" variant="danger" icon={Ban} onClick={onCancel}>
            {t("admin.broadcast.stop")}
          </Button>
        )}
      </div>
    </Card>
  );
}
