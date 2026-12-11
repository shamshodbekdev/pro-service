import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { History, Save, ShieldCheck, Smile } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { categoryIcon } from "@/lib/brands";
import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Card,
  Empty,
  ErrorState,
  ListSkeleton,
  SectionTitle,
  Sheet,
  Toggle,
} from "@/components/ui";
import { useApiError } from "@/hooks/useApiError";
import { useFormat } from "@/hooks/useFormat";

import { adminApi, adminKeys, type EmojiEntry, type RuntimeSettings } from "../api";
import { AdminHeader, Field, I18nFields, Pager, TextInput } from "../common";
import { hasRole, useAdminRole, usePick } from "../hooks";
import { BitrefillSection, CardsSection, PaymentFields } from "./PaymentSettings";

const TOGGLES = [
  "custom_emoji_enabled",
  "low_stock_alerts",
  "post_reviews_to_channel",
  "maintenance_mode",
] as const;
const NUMBERS = ["referral_points_registration", "referral_points_purchase"] as const;

export function SettingsPage() {
  const q = useQuery({ queryKey: adminKeys.settings, queryFn: adminApi.settings });
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (!q.data) return <ListSkeleton rows={4} />;
  return <SettingsForm saved={q.data} />;
}

function SettingsForm({ saved }: { saved: RuntimeSettings }) {
  const { t } = useTranslation();
  const toast = useToast();
  const onError = useApiError();
  const qc = useQueryClient();
  const [draft, setDraft] = useState<RuntimeSettings>(saved);
  const superAdmin = hasRole(useAdminRole(), "super_admin");
  const save = useMutation({
    mutationFn: (body: Partial<RuntimeSettings>) => adminApi.updateSettings(body),
    onSuccess: (data) => {
      qc.setQueryData(adminKeys.settings, data);
      toast(t("admin.saved"), "success");
    },
    onError,
  });

  const set = (patch: Partial<RuntimeSettings>) => setDraft({ ...draft, ...patch });
  const changed = (Object.keys(draft) as (keyof RuntimeSettings)[]).filter(
    (k) => JSON.stringify(draft[k]) !== JSON.stringify(saved[k]),
  );

  return (
    <div className="space-y-6 pb-24">
      <AdminHeader title={t("admin.nav.settings")} subtitle={t("admin.settings.hint")} />
      <Card className="divide-y divide-line p-0">
        {TOGGLES.map((key) => (
          <div key={key} className="flex items-center justify-between gap-3 px-4 py-3">
            <div className="min-w-0">
              <p className="text-sm font-medium">{t(`admin.settings.${key}`)}</p>
              <p className="text-xs text-muted">{t(`admin.settings.${key}_hint`)}</p>
            </div>
            <Toggle
              checked={draft[key]}
              onChange={(v) => set({ [key]: v })}
              label={t(`admin.settings.${key}`)}
            />
          </div>
        ))}
      </Card>
      <Card className="grid gap-4 sm:grid-cols-2">
        <Field label={t("admin.settings.brand_name")}>
          <TextInput
            value={draft.brand_name}
            maxLength={64}
            onChange={(e) => set({ brand_name: e.target.value })}
          />
        </Field>
        <Field label={t("admin.settings.support_username")}>
          <TextInput
            value={draft.support_username}
            placeholder="username"
            onChange={(e) => set({ support_username: e.target.value.replace(/^@/, "") })}
          />
        </Field>
        <Field label={t("admin.settings.reviews_channel_url")}>
          <TextInput
            value={draft.reviews_channel_url}
            placeholder="https://t.me/…"
            onChange={(e) => set({ reviews_channel_url: e.target.value })}
          />
        </Field>
        {NUMBERS.map((key) => (
          <Field key={key} label={t(`admin.settings.${key}`)}>
            <TextInput
              inputMode="numeric"
              value={String(draft[key])}
              onChange={(e) => set({ [key]: Number(e.target.value.replace(/\D/g, "")) || 0 })}
            />
          </Field>
        ))}
      </Card>
      <Card className="space-y-4">
        <I18nFields
          label={t("admin.settings.welcome_text")}
          value={draft.welcome_text}
          onChange={(welcome_text) => set({ welcome_text })}
          multiline
        />
        <I18nFields
          label={t("admin.settings.support_text")}
          value={draft.support_text}
          onChange={(support_text) => set({ support_text })}
          multiline
        />
      </Card>

      {superAdmin && (
        <>
          <CardsSection />
          <PaymentFields draft={draft} set={set} />
          <BitrefillSection />
        </>
      )}

      <CategoriesSection />
      <EmojiSection />

      {changed.length > 0 && (
        <div className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-surface/95 px-4 pt-3 pb-safe backdrop-blur-xl lg:left-64">
          <div className="mx-auto max-w-5xl">
            <Button
              size="lg"
              variant="success"
              block
              icon={Save}
              loading={save.isPending}
              onClick={() => save.mutate(Object.fromEntries(changed.map((k) => [k, draft[k]])))}
            >
              {t("admin.save_n", { count: changed.length })}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

function CategoriesSection() {
  const { t } = useTranslation();
  const pick = usePick();
  const onError = useApiError();
  const qc = useQueryClient();
  const cats = useQuery({ queryKey: adminKeys.categories, queryFn: adminApi.categories });
  const toggle = useMutation({
    mutationFn: ({ id, is_active }: { id: number; is_active: boolean }) =>
      adminApi.updateCategory(id, { is_active }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: adminKeys.categories }),
    onError,
  });
  return (
    <section>
      <SectionTitle>{t("admin.settings.categories")}</SectionTitle>
      <Card className="divide-y divide-line p-0">
        {cats.data?.map((c) => {
          const Icon = categoryIcon(c.slug);
          return (
            <div key={c.id} className="flex items-center gap-3 px-4 py-3">
              <span className="grid size-9 place-items-center rounded-xl bg-accent-soft text-accent">
                <Icon className="size-[18px]" />
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{pick(c.name)}</p>
                <p className="text-xs text-muted">
                  {t("home.products_count", { count: c.product_count })}
                </p>
              </div>
              <Toggle
                checked={c.is_active}
                onChange={(v) => toggle.mutate({ id: c.id, is_active: v })}
                label={pick(c.name)}
              />
            </div>
          );
        })}
      </Card>
    </section>
  );
}

function EmojiSection() {
  const { t } = useTranslation();
  const toast = useToast();
  const onError = useApiError();
  const qc = useQueryClient();
  const list = useQuery({ queryKey: adminKeys.emoji, queryFn: adminApi.emoji });
  const [edit, setEdit] = useState<EmojiEntry | null>(null);
  const save = useMutation({
    mutationFn: (e: EmojiEntry) =>
      adminApi.updateEmoji(e.key, {
        custom_emoji_id: e.custom_emoji_id || null,
        fallback: e.fallback,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: adminKeys.emoji });
      setEdit(null);
      toast(t("admin.saved"), "success");
    },
    onError,
  });
  return (
    <section>
      <SectionTitle>{t("admin.settings.emoji")}</SectionTitle>
      <p className="mb-3 text-sm text-muted">{t("admin.settings.emoji_hint")}</p>
      {list.isPending ? (
        <ListSkeleton rows={3} />
      ) : list.isError ? (
        <ErrorState error={list.error} />
      ) : list.data.length === 0 ? (
        <Empty icon={Smile} title="—" />
      ) : (
        <Card className="max-h-[28rem] divide-y divide-line overflow-y-auto p-0">
          {list.data.map((e) => (
            <button
              key={e.key}
              onClick={() => setEdit(e)}
              className="flex w-full items-center gap-3 px-4 py-2.5 text-left active:bg-surface-2"
            >
              <span className="w-7 text-center text-xl">{e.fallback}</span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium">{e.description || e.key}</span>
                <span className="block truncate font-mono text-xs text-muted">{e.key}</span>
              </span>
              {e.custom_emoji_id ? (
                <Badge tone="success">Premium</Badge>
              ) : (
                <Badge>{t("admin.settings.fallback")}</Badge>
              )}
            </button>
          ))}
        </Card>
      )}
      <Sheet
        open={edit !== null}
        onClose={() => setEdit(null)}
        title={edit?.description || edit?.key}
      >
        {edit && (
          <div className="space-y-4">
            <Field label={t("admin.settings.emoji_id")} hint={t("admin.settings.emoji_id_hint")}>
              <TextInput
                inputMode="numeric"
                value={edit.custom_emoji_id ?? ""}
                onChange={(e) =>
                  setEdit({ ...edit, custom_emoji_id: e.target.value.replace(/\D/g, "") })
                }
              />
            </Field>
            <Field label={t("admin.settings.fallback")}>
              <TextInput
                value={edit.fallback}
                maxLength={16}
                onChange={(e) => setEdit({ ...edit, fallback: e.target.value })}
              />
            </Field>
            <Button
              block
              size="lg"
              variant="success"
              loading={save.isPending}
              onClick={() => save.mutate(edit)}
            >
              {t("admin.save")}
            </Button>
          </div>
        )}
      </Sheet>
    </section>
  );
}

export function AdminsPage() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: adminKeys.admins, queryFn: adminApi.admins });
  return (
    <>
      <AdminHeader title={t("admin.nav.admins")} subtitle={t("admin.admins.hint")} />
      {q.isPending ? (
        <ListSkeleton rows={3} />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : (
        <Card className="divide-y divide-line p-0">
          {q.data.map((a) => (
            <Link
              key={a.user_id}
              to="/admin/users/$userId"
              params={{ userId: String(a.user_id) }}
              className="flex items-center gap-3 px-4 py-3 active:bg-surface-2"
            >
              <span className="grid size-9 place-items-center rounded-xl bg-accent-soft text-accent">
                <ShieldCheck className="size-[18px]" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-semibold">{a.name ?? a.user_id}</span>
                <span className="block truncate text-xs text-muted">
                  {a.username ? `@${a.username} · ${a.user_id}` : a.user_id}
                </span>
              </span>
              <Badge tone={a.role === "super_admin" ? "accent" : "neutral"}>
                {t(`admin.roles.${a.role}`)}
              </Badge>
            </Link>
          ))}
        </Card>
      )}
    </>
  );
}

export function AuditPage() {
  const { t } = useTranslation();
  const f = useFormat();
  const [page, setPage] = useState(1);
  const q = useQuery({ queryKey: adminKeys.audit(page), queryFn: () => adminApi.audit(page) });
  return (
    <>
      <AdminHeader title={t("admin.nav.audit")} />
      {q.isPending ? (
        <ListSkeleton rows={6} />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : q.data.items.length === 0 ? (
        <Empty icon={History} title={t("admin.audit.empty")} />
      ) : (
        <>
          <Card className="divide-y divide-line p-0">
            {q.data.items.map((a) => (
              <div key={a.id} className="px-4 py-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-sm font-semibold">{a.action}</span>
                  <span className="text-xs text-muted">{f.dateTime(a.created_at)}</span>
                </div>
                <p className="truncate text-xs text-muted">
                  {a.entity} {a.entity_id ?? ""} · admin {a.admin_id}
                  {Object.keys(a.data).length > 0 && ` · ${JSON.stringify(a.data)}`}
                </p>
              </div>
            ))}
          </Card>
          <Pager page={q.data.page} pages={q.data.pages} onPage={setPage} />
        </>
      )}
    </>
  );
}
