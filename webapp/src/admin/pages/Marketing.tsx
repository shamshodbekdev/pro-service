import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Image, Plus, TicketPercent, Trash2 } from "lucide-react";
import { useState } from "react";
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
  Toggle,
} from "@/components/ui";
import { useApiError } from "@/hooks/useApiError";
import { useFormat } from "@/hooks/useFormat";
import { confirm } from "@/lib/telegram";

import {
  adminApi,
  adminKeys,
  type AdminBanner,
  type BannerInput,
  type Promo,
  type PromoInput,
} from "../api";
import { AdminHeader, Field, I18nFields, MoneyInput, Select, TextInput } from "../common";
import { usePick } from "../hooks";

const EMPTY_PROMO: PromoInput = {
  code: "",
  kind: "percent",
  value: 10,
  max_uses: null,
  per_user_limit: 1,
  min_order: 0,
  expires_at: null,
  is_active: true,
  product_ids: [],
};

export function PromosPage() {
  const { t } = useTranslation();
  const f = useFormat();
  const toast = useToast();
  const onError = useApiError();
  const qc = useQueryClient();
  const list = useQuery({ queryKey: adminKeys.promos, queryFn: adminApi.promos });
  const [edit, setEdit] = useState<{ id?: number; data: PromoInput } | null>(null);
  const save = useMutation({
    mutationFn: () => adminApi.savePromo(edit?.data ?? EMPTY_PROMO, edit?.id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: adminKeys.promos });
      setEdit(null);
      toast(t("admin.saved"), "success");
    },
    onError,
  });
  const set = (patch: Partial<PromoInput>) =>
    setEdit((e) => (e ? { ...e, data: { ...e.data, ...patch } } : e));
  const open = (p?: Promo) =>
    setEdit(
      p
        ? {
            id: p.id,
            data: {
              code: p.code,
              kind: p.kind,
              value: p.value,
              max_uses: p.max_uses,
              per_user_limit: p.per_user_limit,
              min_order: p.min_order,
              expires_at: p.expires_at,
              is_active: p.is_active,
              product_ids: p.product_ids,
            },
          }
        : { data: EMPTY_PROMO },
    );
  const valueLabel = (p: Pick<Promo, "kind" | "value">) =>
    p.kind === "percent" ? `−${p.value}%` : `−${f.money(p.value)}`;

  return (
    <>
      <AdminHeader
        title={t("admin.nav.promos")}
        action={
          <Button size="sm" icon={Plus} onClick={() => open()}>
            {t("admin.promos.new")}
          </Button>
        }
      />
      {list.isPending ? (
        <ListSkeleton rows={4} />
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      ) : list.data.length === 0 ? (
        <Empty icon={TicketPercent} title={t("admin.promos.empty")} />
      ) : (
        <div className="grid gap-2 md:grid-cols-2">
          {list.data.map((p) => (
            <Card
              key={p.id}
              onClick={() => open(p)}
              className={clsx("flex items-center gap-3", !p.is_active && "opacity-60")}
            >
              <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent">
                <TicketPercent className="size-5" />
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate font-mono font-bold tracking-wide">{p.code}</p>
                <p className="text-xs text-muted">
                  {t("admin.promos.used", { used: p.used_count, max: p.max_uses ?? "∞" })}
                  {p.expires_at && ` · ${f.date(p.expires_at)}`}
                </p>
              </div>
              <Badge tone={p.is_active ? "success" : "neutral"}>{valueLabel(p)}</Badge>
            </Card>
          ))}
        </div>
      )}

      <Sheet
        open={edit !== null}
        onClose={() => setEdit(null)}
        title={edit?.id ? t("admin.promos.edit") : t("admin.promos.new")}
      >
        {edit && (
          <div className="space-y-4">
            <Field label={t("admin.promos.code")}>
              <TextInput
                value={edit.data.code}
                maxLength={32}
                className="font-mono uppercase"
                onChange={(e) => set({ code: e.target.value.toUpperCase() })}
              />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label={t("admin.promos.kind")}>
                <Select
                  value={edit.data.kind}
                  onChange={(v) =>
                    set({ kind: v as Promo["kind"], value: v === "percent" ? 10 : 1_000_000 })
                  }
                  options={[
                    { value: "percent", label: t("admin.promos.percent") },
                    { value: "fixed", label: t("admin.promos.fixed") },
                  ]}
                />
              </Field>
              <Field label={t("admin.promos.value")}>
                {edit.data.kind === "percent" ? (
                  <TextInput
                    inputMode="numeric"
                    value={String(edit.data.value)}
                    onChange={(e) =>
                      set({ value: Math.min(100, Number(e.target.value.replace(/\D/g, "")) || 0) })
                    }
                  />
                ) : (
                  <MoneyInput value={edit.data.value} onChange={(v) => set({ value: v ?? 0 })} />
                )}
              </Field>
              <Field label={t("admin.promos.max_uses")}>
                <TextInput
                  inputMode="numeric"
                  placeholder="∞"
                  value={edit.data.max_uses === null ? "" : String(edit.data.max_uses)}
                  onChange={(e) =>
                    set({ max_uses: Number(e.target.value.replace(/\D/g, "")) || null })
                  }
                />
              </Field>
              <Field label={t("admin.promos.per_user")}>
                <TextInput
                  inputMode="numeric"
                  value={String(edit.data.per_user_limit)}
                  onChange={(e) =>
                    set({ per_user_limit: Number(e.target.value.replace(/\D/g, "")) || 1 })
                  }
                />
              </Field>
              <Field label={t("admin.promos.min_order")}>
                <MoneyInput
                  value={edit.data.min_order}
                  onChange={(v) => set({ min_order: v ?? 0 })}
                />
              </Field>
              <Field label={t("admin.promos.expires")}>
                <TextInput
                  type="date"
                  value={edit.data.expires_at?.slice(0, 10) ?? ""}
                  onChange={(e) =>
                    set({ expires_at: e.target.value ? `${e.target.value}T23:59:59Z` : null })
                  }
                />
              </Field>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium">{t("admin.active")}</span>
              <Toggle
                checked={edit.data.is_active}
                onChange={(v) => set({ is_active: v })}
                label={t("admin.active")}
              />
            </div>
            <Button
              block
              size="lg"
              variant="success"
              disabled={edit.data.code.length < 2 || edit.data.value <= 0}
              loading={save.isPending}
              onClick={() => save.mutate()}
            >
              {t("admin.save")}
            </Button>
          </div>
        )}
      </Sheet>
    </>
  );
}

const GRADIENTS = [
  "from-violet-600 to-indigo-600",
  "from-sky-500 to-violet-600",
  "from-orange-500 to-rose-500",
  "from-emerald-500 to-teal-600",
  "from-pink-500 to-fuchsia-600",
  "from-amber-500 to-orange-600",
];

const EMPTY_BANNER: BannerInput = {
  title: {},
  subtitle: {},
  gradient: GRADIENTS[0] ?? "",
  product_id: null,
  link: null,
  position: 0,
  is_active: true,
};

export function BannersPage() {
  const { t } = useTranslation();
  const pick = usePick();
  const toast = useToast();
  const onError = useApiError();
  const qc = useQueryClient();
  const list = useQuery({ queryKey: adminKeys.banners, queryFn: adminApi.banners });
  const products = useQuery({ queryKey: adminKeys.products, queryFn: adminApi.products });
  const [edit, setEdit] = useState<{ id?: number; data: BannerInput } | null>(null);
  const refresh = () => void qc.invalidateQueries({ queryKey: adminKeys.banners });
  const save = useMutation({
    mutationFn: () => adminApi.saveBanner(edit?.data ?? EMPTY_BANNER, edit?.id),
    onSuccess: () => {
      refresh();
      setEdit(null);
      toast(t("admin.saved"), "success");
    },
    onError,
  });
  const remove = useMutation({
    mutationFn: (id: number) => adminApi.deleteBanner(id),
    onSuccess: () => {
      refresh();
      setEdit(null);
    },
    onError,
  });
  const set = (patch: Partial<BannerInput>) =>
    setEdit((e) => (e ? { ...e, data: { ...e.data, ...patch } } : e));
  const open = (b?: AdminBanner) =>
    setEdit(b ? { id: b.id, data: { ...b } } : { data: EMPTY_BANNER });

  return (
    <>
      <AdminHeader
        title={t("admin.nav.banners")}
        action={
          <Button size="sm" icon={Plus} onClick={() => open()}>
            {t("admin.banners.new")}
          </Button>
        }
      />
      {list.isPending ? (
        <ListSkeleton rows={3} />
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      ) : list.data.length === 0 ? (
        <Empty icon={Image} title={t("admin.banners.empty")} />
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {list.data.map((b) => (
            <button
              key={b.id}
              onClick={() => open(b)}
              className={clsx(
                "relative h-28 overflow-hidden rounded-card bg-linear-135 p-4 text-left",
                b.gradient,
                !b.is_active && "opacity-50",
              )}
            >
              <p className="text-lg leading-tight font-extrabold text-white">{pick(b.title)}</p>
              <p className="mt-1 text-sm text-white/90">{pick(b.subtitle)}</p>
              {!b.is_active && (
                <Badge className="absolute right-3 bottom-3">{t("admin.hidden")}</Badge>
              )}
            </button>
          ))}
        </div>
      )}
      <Sheet
        open={edit !== null}
        onClose={() => setEdit(null)}
        title={edit?.id ? t("admin.banners.edit") : t("admin.banners.new")}
      >
        {edit && (
          <div className="space-y-4">
            <div className={clsx("h-24 rounded-card bg-linear-135 p-4", edit.data.gradient)}>
              <p className="font-extrabold text-white">
                {pick(edit.data.title) || t("admin.banners.preview")}
              </p>
              <p className="text-sm text-white/90">{pick(edit.data.subtitle)}</p>
            </div>
            <I18nFields
              label={t("admin.banners.title")}
              value={edit.data.title}
              onChange={(title) => set({ title })}
            />
            <I18nFields
              label={t("admin.banners.subtitle")}
              value={edit.data.subtitle}
              onChange={(subtitle) => set({ subtitle })}
            />
            <Field label={t("admin.banners.color")}>
              <div className="flex flex-wrap gap-2">
                {GRADIENTS.map((g) => (
                  <button
                    key={g}
                    aria-label={g}
                    onClick={() => set({ gradient: g })}
                    className={clsx(
                      "size-9 rounded-full bg-linear-135",
                      g,
                      edit.data.gradient === g &&
                        "ring-2 ring-accent ring-offset-2 ring-offset-surface",
                    )}
                  />
                ))}
              </div>
            </Field>
            <Field label={t("admin.banners.product")}>
              <Select
                value={String(edit.data.product_id ?? "")}
                onChange={(v) => set({ product_id: v ? Number(v) : null })}
                options={[
                  { value: "", label: "—" },
                  ...(products.data ?? []).map((p) => ({
                    value: String(p.id),
                    label: pick(p.name),
                  })),
                ]}
              />
            </Field>
            <Field label={t("admin.banners.link")} hint={t("admin.banners.link_hint")}>
              <TextInput
                value={edit.data.link ?? ""}
                placeholder="https://"
                onChange={(e) => set({ link: e.target.value || null })}
              />
            </Field>
            <div className="flex items-center justify-between">
              <span className="text-sm font-medium">{t("admin.active")}</span>
              <Toggle
                checked={edit.data.is_active}
                onChange={(v) => set({ is_active: v })}
                label={t("admin.active")}
              />
            </div>
            <Button
              block
              size="lg"
              variant="success"
              disabled={!pick(edit.data.title)}
              loading={save.isPending}
              onClick={() => save.mutate()}
            >
              {t("admin.save")}
            </Button>
            {edit.id !== undefined && (
              <Button
                block
                variant="danger"
                icon={Trash2}
                loading={remove.isPending}
                onClick={async () => {
                  if (edit.id !== undefined && (await confirm(t("admin.banners.delete_confirm"))))
                    remove.mutate(edit.id);
                }}
              >
                {t("admin.delete")}
              </Button>
            )}
          </div>
        )}
      </Sheet>
    </>
  );
}
