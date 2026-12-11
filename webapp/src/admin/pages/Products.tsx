import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import clsx from "clsx";
import { Boxes, PackagePlus, Plus, Save, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { BrandLogo } from "@/components/brand";
import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Card,
  Chip,
  Empty,
  ErrorState,
  ListSkeleton,
  SectionTitle,
  Toggle,
} from "@/components/ui";
import { useApiError } from "@/hooks/useApiError";
import { useFormat } from "@/hooks/useFormat";

import {
  adminApi,
  adminKeys,
  type AdminCategory,
  type AdminProduct,
  type ProductPatch,
} from "../api";
import { AdminHeader, Field, I18nFields, MoneyInput, Select, TextArea, TextInput } from "../common";
import { hasRole, useAdminRole, usePick } from "../hooks";
import { DeliveryCard } from "./DeliverySettings";

export function ProductsPage() {
  const { t } = useTranslation();
  const f = useFormat();
  const pick = usePick();
  const role = useAdminRole();
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState<number | null>(null);
  const products = useQuery({ queryKey: adminKeys.products, queryFn: adminApi.products });
  const categories = useQuery({ queryKey: adminKeys.categories, queryFn: adminApi.categories });
  const items = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (products.data ?? []).filter(
      (p) =>
        (category === null || p.category_id === category) &&
        (!q || `${pick(p.name)} ${p.service} ${p.slug}`.toLowerCase().includes(q)),
    );
  }, [products.data, query, category, pick]);

  return (
    <>
      <AdminHeader
        title={t("admin.nav.products")}
        subtitle={products.data ? t("admin.total_n", { count: products.data.length }) : undefined}
        action={
          hasRole(role, "admin") && (
            <Link
              to="/admin/products/new"
              className="inline-flex h-10 items-center gap-1.5 rounded-xl bg-accent px-3 text-sm font-semibold text-white"
            >
              <Plus className="size-4" />
              {t("admin.products.new")}
            </Link>
          )
        }
      />
      <div className="mb-3 flex h-11 items-center gap-2 rounded-xl border border-line bg-surface px-3 focus-within:border-accent">
        <Search className="size-[18px] text-muted" />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t("home.search")}
          className="h-full min-w-0 flex-1 bg-transparent outline-none placeholder:text-muted"
        />
      </div>
      <div className="no-scrollbar -mx-4 mb-4 flex gap-2 overflow-x-auto px-4">
        <Chip active={category === null} onClick={() => setCategory(null)}>
          {t("common.all")}
        </Chip>
        {categories.data?.map((c) => (
          <Chip key={c.id} active={category === c.id} onClick={() => setCategory(c.id)}>
            {pick(c.name)} {!c.is_active && "·"}
          </Chip>
        ))}
      </div>
      {products.isPending ? (
        <ListSkeleton rows={6} />
      ) : products.isError ? (
        <ErrorState error={products.error} onRetry={() => void products.refetch()} />
      ) : items.length === 0 ? (
        <Empty icon={Boxes} title={t("catalog.no_results")} />
      ) : (
        <div className="grid gap-2 md:grid-cols-2">
          {items.map((p) => (
            <Link
              key={p.id}
              to="/admin/products/$productId"
              params={{ productId: String(p.id) }}
              className={clsx(
                "flex items-center gap-3 rounded-card border border-line bg-surface p-3 shadow-card active:scale-[0.99]",
                !p.is_active && "opacity-60",
              )}
            >
              <BrandLogo service={p.service} name={pick(p.name)} size="sm" />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold">{pick(p.name)}</p>
                <p className="text-xs text-muted">
                  {f.duration(p.duration_days)} ·{" "}
                  {t("admin.products.sold_n", { count: p.sold_count })}
                </p>
              </div>
              <div className="shrink-0 text-right">
                <p className="text-sm font-bold whitespace-nowrap tabular-nums">
                  {f.money(p.price)}
                </p>
                <Badge
                  tone={
                    p.stock === 0
                      ? "danger"
                      : p.stock <= p.low_stock_threshold
                        ? "warning"
                        : "neutral"
                  }
                >
                  {t("admin.products.stock_n", { count: p.stock })}
                </Badge>
              </div>
            </Link>
          ))}
        </div>
      )}
    </>
  );
}

type Draft = Required<Pick<ProductPatch, "name" | "short_description" | "description">> &
  Omit<ProductPatch, "name" | "short_description" | "description">;

function draftOf(p: AdminProduct | undefined): Draft {
  return {
    category_id: p?.category_id,
    service: p?.service ?? "",
    name: p?.name ?? {},
    short_description: p?.short_description ?? {},
    description: p?.description ?? {},
    duration_days: p?.duration_days ?? 30,
    price: p?.price ?? 0,
    old_price: p?.old_price ?? null,
    is_active: p?.is_active ?? true,
    is_popular: p?.is_popular ?? false,
    auto_renew_available: p?.auto_renew_available ?? true,
    position: p?.position ?? 0,
    low_stock_threshold: p?.low_stock_threshold ?? 3,
    custom_emoji_id: p?.custom_emoji_id ?? "",
    delivery_type: p?.delivery_type ?? "stock",
    bitrefill_product_id: p?.bitrefill_product_id ?? "",
    bitrefill_package_id: p?.bitrefill_package_id ?? "",
    bitrefill_value: p?.bitrefill_value ?? "",
    bitrefill_name: p?.bitrefill_name ?? "",
    bitrefill_cost: p?.bitrefill_cost ?? "",
    bitrefill_currency: p?.bitrefill_currency ?? "",
  };
}

export function ProductEditPage({ productId }: { productId: number | null }) {
  const product = useQuery({
    queryKey: adminKeys.product(productId ?? 0),
    queryFn: () => adminApi.product(productId ?? 0),
    enabled: productId !== null,
  });
  const categories = useQuery({ queryKey: adminKeys.categories, queryFn: adminApi.categories });
  if (productId !== null && product.isError)
    return <ErrorState error={product.error} onRetry={() => void product.refetch()} />;
  if ((productId !== null && !product.data) || !categories.data) return <ListSkeleton rows={4} />;
  return (
    <ProductEditor
      key={product.data?.id ?? "new"}
      productId={productId}
      product={product.data}
      categories={categories.data}
    />
  );
}

function ProductEditor({
  productId,
  product: p,
  categories,
}: {
  productId: number | null;
  product: AdminProduct | undefined;
  categories: AdminCategory[];
}) {
  const { t } = useTranslation();
  const pick = usePick();
  const toast = useToast();
  const onError = useApiError();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const role = useAdminRole();
  const canEdit = hasRole(role, "admin");
  const isNew = productId === null;
  const [draft, setDraft] = useState<Draft>(() => ({
    ...draftOf(p),
    category_id: p?.category_id ?? categories[0]?.id,
  }));
  const [slug, setSlug] = useState("");
  const [lines, setLines] = useState("");

  const save = useMutation({
    mutationFn: () => {
      const body: ProductPatch = { ...draft, clear_old_price: draft.old_price === null };
      if (body.old_price === null) delete body.old_price;
      return isNew
        ? adminApi.createProduct({ ...body, slug })
        : adminApi.updateProduct(productId, body);
    },
    onSuccess: (p) => {
      void qc.invalidateQueries({ queryKey: adminKeys.all });
      toast(t("admin.saved"), "success");
      if (isNew)
        void navigate({
          to: "/admin/products/$productId",
          params: { productId: String(p.id) },
          replace: true,
        });
    },
    onError,
  });
  const stock = useMutation({
    mutationFn: () => adminApi.addStock(productId ?? 0, lines.split("\n")),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: adminKeys.all });
      setLines("");
      toast(
        t("admin.products.stock_added", { added: r.added, duplicates: r.duplicates }),
        "success",
      );
    },
    onError,
  });

  const set = (patch: Partial<Draft>) => setDraft((d) => ({ ...d, ...patch }));
  const lineCount = lines.split("\n").filter((l) => l.trim()).length;

  return (
    <div className="space-y-5 pb-24">
      <AdminHeader
        title={isNew ? t("admin.products.new") : pick(p?.name)}
        subtitle={p ? `${p.slug} · ${t("admin.products.stock_n", { count: p.stock })}` : undefined}
        action={p && <BrandLogo service={p.service} name={pick(p.name)} />}
      />
      <fieldset disabled={!canEdit} className="space-y-5">
        <Card className="space-y-4">
          {isNew && (
            <Field label="Slug" hint={t("admin.products.slug_hint")}>
              <TextInput
                value={slug}
                onChange={(e) => setSlug(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-"))}
              />
            </Field>
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t("admin.products.category")}>
              <Select
                value={String(draft.category_id ?? "")}
                onChange={(v) => set({ category_id: Number(v) })}
                options={categories.map((c) => ({
                  value: String(c.id),
                  label: pick(c.name),
                }))}
              />
            </Field>
            <Field label={t("admin.products.service")} hint={t("admin.products.service_hint")}>
              <TextInput
                value={draft.service ?? ""}
                onChange={(e) => set({ service: e.target.value.toLowerCase() })}
              />
            </Field>
            <Field label={t("admin.products.price")}>
              <MoneyInput value={draft.price ?? 0} onChange={(v) => set({ price: v ?? 0 })} />
            </Field>
            <Field label={t("admin.products.old_price")} hint={t("admin.products.old_price_hint")}>
              <MoneyInput value={draft.old_price ?? null} onChange={(v) => set({ old_price: v })} />
            </Field>
            <Field label={t("admin.products.duration")}>
              <TextInput
                inputMode="numeric"
                value={String(draft.duration_days ?? "")}
                onChange={(e) =>
                  set({ duration_days: Number(e.target.value.replace(/\D/g, "")) || 0 })
                }
              />
            </Field>
            <Field label={t("admin.products.position")}>
              <TextInput
                inputMode="numeric"
                value={String(draft.position ?? 0)}
                onChange={(e) =>
                  set({ position: Number(e.target.value.replace(/[^\d-]/g, "")) || 0 })
                }
              />
            </Field>
          </div>
        </Card>
        <DeliveryCard draft={draft} price={draft.price ?? 0} set={set} />
        <Card className="divide-y divide-line p-0">
          {(["is_active", "is_popular", "auto_renew_available"] as const).map((key) => (
            <div key={key} className="flex items-center justify-between gap-3 px-4 py-3">
              <span className="text-sm font-medium">{t(`admin.products.${key}`)}</span>
              <Toggle
                checked={Boolean(draft[key])}
                onChange={(v) => set({ [key]: v })}
                label={t(`admin.products.${key}`)}
                disabled={!canEdit}
              />
            </div>
          ))}
        </Card>
        <Card className="space-y-4">
          <I18nFields
            label={t("admin.products.name")}
            value={draft.name}
            onChange={(name) => set({ name })}
          />
          <I18nFields
            label={t("admin.products.short")}
            value={draft.short_description}
            onChange={(short_description) => set({ short_description })}
          />
          <I18nFields
            label={t("admin.products.description")}
            value={draft.description}
            onChange={(description) => set({ description })}
            multiline
          />
        </Card>
        <Card className="grid gap-4 sm:grid-cols-2">
          <Field label={t("admin.products.low_stock")}>
            <TextInput
              inputMode="numeric"
              value={String(draft.low_stock_threshold ?? 0)}
              onChange={(e) =>
                set({ low_stock_threshold: Number(e.target.value.replace(/\D/g, "")) || 0 })
              }
            />
          </Field>
          <Field label={t("admin.products.emoji_id")} hint={t("admin.products.emoji_hint")}>
            <TextInput
              inputMode="numeric"
              value={draft.custom_emoji_id ?? ""}
              onChange={(e) => set({ custom_emoji_id: e.target.value.replace(/\D/g, "") })}
            />
          </Field>
        </Card>
      </fieldset>

      {!isNew && canEdit && draft.delivery_type === "stock" && (
        <section>
          <SectionTitle>{t("admin.products.add_stock")}</SectionTitle>
          <Card className="space-y-3">
            <TextArea
              rows={5}
              value={lines}
              onChange={(e) => setLines(e.target.value)}
              placeholder={t("admin.products.stock_placeholder")}
              className="font-mono text-sm"
            />
            <p className="text-xs text-muted">{t("admin.products.stock_hint")}</p>
            <Button
              variant="soft"
              icon={PackagePlus}
              block
              disabled={lineCount === 0}
              loading={stock.isPending}
              onClick={() => stock.mutate()}
            >
              {t("admin.products.add_n", { count: lineCount })}
            </Button>
          </Card>
        </section>
      )}

      {canEdit && (
        <div className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-surface/95 px-4 pt-3 pb-safe backdrop-blur-xl lg:left-64">
          <div className="mx-auto max-w-5xl">
            <Button
              size="lg"
              variant="success"
              block
              icon={Save}
              loading={save.isPending}
              disabled={isNew && slug.length < 2}
              onClick={() => save.mutate()}
            >
              {isNew ? t("admin.products.create") : t("admin.save")}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
