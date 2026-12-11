import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CreditCard, KeyRound, Pencil, Plug, Plus, Trash2, Wallet } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Card,
  ErrorState,
  ListSkeleton,
  SectionTitle,
  Sheet,
  Toggle,
} from "@/components/ui";
import { useApiError } from "@/hooks/useApiError";
import { useFormat } from "@/hooks/useFormat";
import { confirm, haptic } from "@/lib/telegram";

import {
  adminApi,
  adminKeys,
  type CardInput,
  type PaymentCard,
  type RuntimeSettings,
} from "../api";
import { Field, I18nFields, Select, TextInput } from "../common";

const CARD_TYPES: CardInput["card_type"][] = ["humo", "uzcard", "visa", "mastercard", "other"];

/** Payment settings inside the shared settings form (saved with its save bar). */
export function PaymentFields({
  draft,
  set,
}: {
  draft: RuntimeSettings;
  set: (patch: Partial<RuntimeSettings>) => void;
}) {
  const { t } = useTranslation();
  const int = (v: string) => Number(v.replace(/\D/g, "")) || 0;
  return (
    <section className="space-y-3">
      <SectionTitle>{t("admin.pay_settings.title")}</SectionTitle>
      <Card className="grid gap-4 sm:grid-cols-2">
        <Field
          label={t("admin.pay_settings.order_expiry_minutes")}
          hint={t("admin.pay_settings.order_expiry_hint")}
        >
          <TextInput
            inputMode="numeric"
            value={String(draft.order_expiry_minutes)}
            onChange={(e) => set({ order_expiry_minutes: int(e.target.value) })}
          />
        </Field>
        <Field
          label={t("admin.pay_settings.receipt_reminder_minutes")}
          hint={t("admin.pay_settings.receipt_reminder_hint")}
        >
          <TextInput
            inputMode="numeric"
            value={String(draft.receipt_reminder_minutes)}
            onChange={(e) => set({ receipt_reminder_minutes: int(e.target.value) })}
          />
        </Field>
        <Field
          label={t("admin.pay_settings.bitrefill_low_balance")}
          hint={t("admin.pay_settings.bitrefill_low_balance_hint")}
        >
          <TextInput
            inputMode="decimal"
            value={String(draft.bitrefill_low_balance)}
            onChange={(e) => set({ bitrefill_low_balance: Number(e.target.value) || 0 })}
          />
        </Field>
        <Field
          label={t("admin.pay_settings.card_strategy")}
          hint={t("admin.pay_settings.card_strategy_hint")}
        >
          <Select
            value={draft.card_strategy}
            onChange={(v) => set({ card_strategy: v as RuntimeSettings["card_strategy"] })}
            options={(["primary", "round_robin", "least_loaded"] as const).map((v) => ({
              value: v,
              label: t(`admin.pay_settings.strategy_${v}`),
            }))}
          />
        </Field>
      </Card>
      <Card>
        <I18nFields
          label={t("admin.pay_settings.instructions")}
          value={draft.payment_instructions}
          onChange={(payment_instructions) => set({ payment_instructions })}
          multiline
        />
      </Card>
    </section>
  );
}

const EMPTY_CARD: CardInput = {
  number: "",
  holder_name: "",
  card_type: "humo",
  bank: "",
  is_primary: false,
  is_active: true,
};

export function CardsSection() {
  const { t } = useTranslation();
  const toast = useToast();
  const onError = useApiError();
  const qc = useQueryClient();
  const cards = useQuery({ queryKey: adminKeys.cards, queryFn: adminApi.cards });
  const [editing, setEditing] = useState<{ id?: number; data: CardInput } | null>(null);
  const refresh = () => void qc.invalidateQueries({ queryKey: adminKeys.cards });

  const save = useMutation({
    mutationFn: (card: { id?: number; data: CardInput }) => adminApi.saveCard(card.data, card.id),
    onSuccess: () => {
      haptic.success();
      toast(t("admin.saved"), "success");
      setEditing(null);
      refresh();
    },
    onError,
  });
  const remove = useMutation({
    mutationFn: (id: number) => adminApi.deleteCard(id),
    onSuccess: () => {
      toast(t("admin.deleted"), "success");
      refresh();
    },
    onError,
  });
  const toggle = useMutation({
    mutationFn: ({ card, patch }: { card: PaymentCard; patch: Partial<CardInput> }) =>
      adminApi.cardNumber(card.id).then(({ number }) =>
        adminApi.saveCard(
          {
            number,
            holder_name: card.holder_name,
            card_type: card.card_type,
            bank: card.bank,
            is_primary: card.is_primary,
            is_active: card.is_active,
            label: card.label,
            auto_enabled: card.auto_enabled,
            ...patch,
          },
          card.id,
        ),
      ),
    onSuccess: refresh,
    onError,
  });
  const edit = useMutation({
    mutationFn: (card: PaymentCard) => adminApi.cardNumber(card.id),
    onSuccess: ({ number }, card) =>
      setEditing({
        id: card.id,
        data: {
          number,
          holder_name: card.holder_name,
          card_type: card.card_type,
          bank: card.bank,
          is_primary: card.is_primary,
          is_active: card.is_active,
          label: card.label,
          auto_enabled: card.auto_enabled,
        },
      }),
    onError,
  });

  const setData = (patch: Partial<CardInput>) =>
    editing && setEditing({ ...editing, data: { ...editing.data, ...patch } });
  const active = cards.data?.filter((c) => c.is_active).length ?? 0;

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between">
        <SectionTitle>{t("admin.cards.title")}</SectionTitle>
        <Button size="sm" icon={Plus} onClick={() => setEditing({ data: { ...EMPTY_CARD } })}>
          {t("admin.cards.add")}
        </Button>
      </div>
      {cards.isPending ? (
        <ListSkeleton rows={2} />
      ) : cards.isError ? (
        <ErrorState error={cards.error} onRetry={() => void cards.refetch()} />
      ) : (
        <>
          {active === 0 && (
            <Card className="border-danger/40 text-sm text-danger">{t("admin.cards.none")}</Card>
          )}
          <div className="space-y-2">
            {cards.data.map((card) => (
              <Card key={card.id} className="flex items-center gap-3">
                <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent">
                  <CreditCard className="size-5" />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="font-mono text-sm font-bold tabular-nums">{card.masked}</p>
                  <p className="truncate text-xs text-muted">
                    {card.holder_name} · {card.card_type.toUpperCase()}
                    {card.bank ? ` · ${card.bank}` : ""}
                  </p>
                  <div className="mt-1 flex gap-1.5">
                    {card.is_primary && <Badge tone="accent">{t("admin.cards.primary")}</Badge>}
                    {!card.is_active && <Badge tone="neutral">{t("admin.cards.disabled")}</Badge>}
                    {card.label && <Badge tone="neutral">{card.label}</Badge>}
                  </div>
                </div>
                <Toggle
                  checked={card.is_active}
                  onChange={(is_active) => toggle.mutate({ card, patch: { is_active } })}
                  label={t("admin.cards.active")}
                />
                <button
                  aria-label={t("admin.edit")}
                  onClick={() => edit.mutate(card)}
                  className="grid size-9 place-items-center rounded-xl text-muted active:bg-surface-2"
                >
                  <Pencil className="size-4" />
                </button>
                <button
                  aria-label={t("admin.delete")}
                  onClick={async () => {
                    if (await confirm(t("admin.cards.delete_confirm", { card: card.masked })))
                      remove.mutate(card.id);
                  }}
                  className="grid size-9 place-items-center rounded-xl text-danger active:bg-danger/10"
                >
                  <Trash2 className="size-4" />
                </button>
              </Card>
            ))}
          </div>
        </>
      )}
      <Sheet
        open={editing !== null}
        onClose={() => setEditing(null)}
        title={editing?.id ? t("admin.cards.edit") : t("admin.cards.add")}
      >
        {editing && (
          <div className="space-y-4">
            <Field label={t("admin.cards.number")}>
              <TextInput
                inputMode="numeric"
                autoComplete="off"
                value={editing.data.number.replace(/(\d{4})(?=\d)/g, "$1 ")}
                maxLength={23}
                onChange={(e) => setData({ number: e.target.value.replace(/\D/g, "") })}
                className="font-mono tracking-wider"
              />
            </Field>
            <Field label={t("admin.cards.label")}>
              <TextInput
                value={editing.data.label ?? ""}
                maxLength={64}
                onChange={(e) => setData({ label: e.target.value })}
              />
            </Field>
            <Field label={t("admin.cards.holder")}>
              <TextInput
                value={editing.data.holder_name}
                maxLength={128}
                onChange={(e) => setData({ holder_name: e.target.value })}
              />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label={t("admin.cards.type")}>
                <Select
                  value={editing.data.card_type}
                  onChange={(v) => setData({ card_type: v as CardInput["card_type"] })}
                  options={CARD_TYPES.map((c) => ({ value: c, label: c.toUpperCase() }))}
                />
              </Field>
              <Field label={t("admin.cards.bank")}>
                <TextInput
                  value={editing.data.bank}
                  maxLength={64}
                  onChange={(e) => setData({ bank: e.target.value })}
                />
              </Field>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium">{t("admin.cards.primary")}</span>
              <Toggle
                checked={editing.data.is_primary}
                onChange={(is_primary) => setData({ is_primary })}
                label={t("admin.cards.primary")}
              />
            </div>
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium">{t("admin.cards.active")}</span>
              <Toggle
                checked={editing.data.is_active}
                onChange={(is_active) => setData({ is_active })}
                label={t("admin.cards.active")}
              />
            </div>
            <Button
              block
              size="lg"
              variant="success"
              loading={save.isPending}
              disabled={editing.data.number.length < 12 || !editing.data.holder_name.trim()}
              onClick={() => save.mutate(editing)}
            >
              {t("admin.save")}
            </Button>
          </div>
        )}
      </Sheet>
    </section>
  );
}

export function BitrefillSection() {
  const { t } = useTranslation();
  const f = useFormat();
  const toast = useToast();
  const onError = useApiError();
  const qc = useQueryClient();
  const status = useQuery({ queryKey: adminKeys.bitrefill, queryFn: adminApi.bitrefill });
  const [key, setKey] = useState("");
  const [open, setOpen] = useState(false);
  const update = () => {
    void qc.invalidateQueries({ queryKey: adminKeys.bitrefill });
    void qc.invalidateQueries({ queryKey: adminKeys.dashboard });
  };

  const save = useMutation({
    mutationFn: () => adminApi.setBitrefillKey(key.trim()),
    onSuccess: (s) => {
      setKey("");
      setOpen(false);
      qc.setQueryData(adminKeys.bitrefill, s);
      update();
      toast(t("admin.bitrefill.saved"), "success");
    },
    onError,
  });
  const remove = useMutation({
    mutationFn: adminApi.removeBitrefillKey,
    onSuccess: (s) => {
      qc.setQueryData(adminKeys.bitrefill, s);
      update();
    },
    onError,
  });
  const test = useMutation({
    mutationFn: adminApi.testBitrefill,
    onSuccess: (r) => {
      if (r.ok) {
        haptic.success();
        toast(
          t("admin.bitrefill.test_ok", {
            balance: r.balance ? `${r.balance.amount} ${r.balance.currency}` : "—",
          }),
          "success",
        );
        update();
      } else {
        haptic.error();
        toast(
          t(`errors.bitrefill_${r.error ?? "api_down"}`, { defaultValue: r.error ?? "" }),
          "error",
        );
      }
    },
    onError,
  });

  if (status.isError)
    return <ErrorState error={status.error} onRetry={() => void status.refetch()} />;
  const s = status.data;

  return (
    <section className="space-y-3">
      <SectionTitle>Bitrefill</SectionTitle>
      <Card className="space-y-4">
        {!s ? (
          <ListSkeleton rows={1} />
        ) : (
          <>
            <div className="flex items-center gap-3">
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent">
                <KeyRound className="size-5" />
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-semibold">{t("admin.bitrefill.key")}</p>
                <p className="font-mono text-xs text-muted">
                  {s.masked ?? t("admin.bitrefill.no_key")}
                  {s.source !== "none" && ` · ${t(`admin.bitrefill.source_${s.source}`)}`}
                </p>
                {s.updated_at && s.source === "db" && (
                  <p className="text-xs text-muted">
                    {t("admin.bitrefill.updated", { date: f.dateTime(s.updated_at) })}
                  </p>
                )}
              </div>
              {s.balance && (
                <Badge tone={s.balance.low ? "danger" : "success"} icon={Wallet}>
                  {s.balance.amount} {s.balance.currency}
                </Badge>
              )}
            </div>
            <div className="grid gap-2 sm:grid-cols-3">
              <Button variant="primary" icon={KeyRound} onClick={() => setOpen(true)}>
                {s.source === "db" ? t("admin.bitrefill.replace") : t("admin.bitrefill.set")}
              </Button>
              <Button
                variant="secondary"
                icon={Plug}
                disabled={s.source === "none"}
                loading={test.isPending}
                onClick={() => test.mutate()}
              >
                {t("admin.bitrefill.test")}
              </Button>
              {s.source === "db" && (
                <Button
                  variant="danger"
                  icon={Trash2}
                  loading={remove.isPending}
                  onClick={async () => {
                    if (await confirm(t("admin.bitrefill.remove_confirm"))) remove.mutate();
                  }}
                >
                  {t("admin.bitrefill.remove")}
                </Button>
              )}
            </div>
            <p className="text-xs text-muted">{t("admin.bitrefill.hint")}</p>
          </>
        )}
      </Card>
      <Sheet open={open} onClose={() => setOpen(false)} title={t("admin.bitrefill.set")}>
        <div className="space-y-4">
          <Field label={t("admin.bitrefill.key")} hint={t("admin.bitrefill.key_hint")}>
            <TextInput
              type="password"
              autoComplete="off"
              spellCheck={false}
              value={key}
              onChange={(e) => setKey(e.target.value)}
              className="font-mono"
            />
          </Field>
          <Button
            block
            size="lg"
            variant="success"
            disabled={key.trim().length < 16}
            loading={save.isPending}
            onClick={() => save.mutate()}
          >
            {t("admin.save")}
          </Button>
        </div>
      </Sheet>
    </section>
  );
}
