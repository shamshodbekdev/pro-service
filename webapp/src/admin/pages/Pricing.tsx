import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { History, RefreshCw, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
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
import { haptic } from "@/lib/telegram";

import {
  adminApi,
  adminKeys,
  type PriceInput,
  type PricingRow,
  type Quote,
  type RuntimeSettings,
} from "../api";
import { AdminHeader, Field, MoneyInput, Segmented, Select, TextInput } from "../common";
import { hasRole, useAdminRole, usePick } from "../hooks";

type NumKey = {
  [K in keyof RuntimeSettings]: RuntimeSettings[K] extends number ? K : never;
}[keyof RuntimeSettings];
type Filter = "all" | "bitrefill" | "manual_cost" | "unprofitable" | "unavailable";
type Sort = "name" | "price" | "profit" | "updated";

const num = (v: string) => {
  const n = Number(v.replace(",", "."));
  return Number.isFinite(n) && v.trim() !== "" ? n : null;
};

/** Pricing engine: costs, exchange rate, markups, profit (ADR-0017). */
export function PricingPage() {
  const { t } = useTranslation();
  const f = useFormat();
  const pick = usePick();
  const role = useAdminRole();
  const toast = useToast();
  const onError = useApiError();
  const qc = useQueryClient();
  const data = useQuery({ queryKey: adminKeys.pricing, queryFn: adminApi.pricing });
  const [filter, setFilter] = useState<Filter>("all");
  const [sort, setSort] = useState<Sort>("name");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [editing, setEditing] = useState<PricingRow | null>(null);
  const [history, setHistory] = useState<PricingRow | null>(null);
  const [bulkMarkup, setBulkMarkup] = useState("");
  const refresh = () => void qc.invalidateQueries({ queryKey: adminKeys.pricing });

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = (data.data?.rows ?? []).filter((r) => {
      if (q && !`${pick(r.name)} ${r.service} ${r.bitrefill_name ?? ""}`.toLowerCase().includes(q))
        return false;
      if (filter === "bitrefill") return r.delivery_type === "bitrefill";
      if (filter === "manual_cost") return r.delivery_type !== "bitrefill";
      if (filter === "unprofitable") return r.quote.unprofitable;
      if (filter === "unavailable") return !r.available;
      return true;
    });
    const key: Record<Sort, (r: PricingRow) => number | string> = {
      name: (r) => pick(r.name).toLowerCase(),
      price: (r) => -r.quote.price,
      profit: (r) => r.quote.profit_percent ?? 1e9,
      updated: (r) => -(r.price_updated_at ? Date.parse(r.price_updated_at) : 0),
    };
    return [...list].sort((a, b) => (key[sort](a) < key[sort](b) ? -1 : 1));
  }, [data.data, query, filter, sort, pick]);

  const bulk = useMutation({
    mutationFn: (scope: "selected" | "all") =>
      adminApi.bulkPrice({
        scope,
        product_ids: scope === "selected" ? [...selected] : [],
        mode: "markup",
        markup_percent: num(bulkMarkup),
      }),
    onSuccess: (r) => {
      haptic.success();
      toast(
        t("admin.pricing.bulk_done", { applied: r.applied, blocked: r.blocked.length }),
        "success",
      );
      setSelected(new Set());
      refresh();
    },
    onError,
  });
  const sync = useMutation({
    mutationFn: adminApi.syncNow,
    onSuccess: () => {
      toast(t("admin.pricing.sync_started"), "success");
      setTimeout(refresh, 5000);
    },
    onError,
  });

  if (data.isError) return <ErrorState error={data.error} onRetry={() => void data.refetch()} />;
  const unprofitable = data.data?.rows.filter((r) => r.quote.unprofitable).length ?? 0;
  const unavailable = data.data?.rows.filter((r) => !r.available).length ?? 0;
  const toggle = (id: number) => {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setSelected(next);
  };

  return (
    <>
      <AdminHeader
        title={t("admin.nav.pricing")}
        subtitle={
          data.data?.last_sync
            ? t("admin.pricing.last_sync", { date: f.dateTime(data.data.last_sync) })
            : undefined
        }
        action={
          <Button
            size="sm"
            variant="secondary"
            icon={RefreshCw}
            loading={sync.isPending || data.data?.sync_running}
            onClick={() => sync.mutate()}
          >
            {t("admin.pricing.sync_now")}
          </Button>
        }
      />
      {hasRole(role, "super_admin") && <RatesPanel />}
      <SectionTitle>{t("admin.pricing.products")}</SectionTitle>
      <div className="relative mb-3">
        <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted" />
        <TextInput
          value={query}
          placeholder={t("admin.search")}
          onChange={(e) => setQuery(e.target.value)}
          className="pl-9"
        />
      </div>
      <Segmented
        value={filter}
        onChange={setFilter}
        options={[
          { value: "all", label: t("admin.pricing.f_all") },
          { value: "bitrefill", label: "Bitrefill" },
          { value: "manual_cost", label: t("admin.pricing.f_own") },
          { value: "unprofitable", label: t("admin.pricing.f_unprofitable"), count: unprofitable },
          { value: "unavailable", label: t("admin.pricing.f_unavailable"), count: unavailable },
        ]}
      />
      <div className="mb-3 flex flex-wrap items-end gap-2">
        <div className="w-40">
          <Select
            value={sort}
            onChange={(v) => setSort(v as Sort)}
            options={(["name", "price", "profit", "updated"] as const).map((v) => ({
              value: v,
              label: t(`admin.pricing.sort_${v}`),
            }))}
          />
        </div>
        <div className="w-24">
          <TextInput
            inputMode="decimal"
            placeholder="%"
            value={bulkMarkup}
            onChange={(e) => setBulkMarkup(e.target.value)}
          />
        </div>
        <Button
          size="sm"
          disabled={num(bulkMarkup) === null || selected.size === 0}
          loading={bulk.isPending}
          onClick={() => bulk.mutate("selected")}
        >
          {t("admin.pricing.markup_selected", { count: selected.size })}
        </Button>
        <Button
          size="sm"
          variant="secondary"
          disabled={num(bulkMarkup) === null}
          loading={bulk.isPending}
          onClick={() => bulk.mutate("all")}
        >
          {t("admin.pricing.markup_all")}
        </Button>
      </div>
      {data.isPending ? (
        <ListSkeleton rows={5} />
      ) : (
        <div className="space-y-2">
          {rows.map((r) => (
            <Card key={r.id} className="flex items-start gap-3">
              <input
                type="checkbox"
                aria-label={pick(r.name)}
                checked={selected.has(r.id)}
                onChange={() => toggle(r.id)}
                className="mt-1 size-4 accent-[var(--color-accent)]"
              />
              <button className="min-w-0 flex-1 text-left" onClick={() => setEditing(r)}>
                <p className="truncate text-sm font-semibold">{pick(r.name)}</p>
                <p className="text-xs text-muted">
                  {r.delivery_type === "bitrefill" ? "Bitrefill" : t("admin.pricing.own")}
                  {r.quote.cost
                    ? ` · ${r.quote.cost} ${r.quote.cost_currency}`
                    : ` · ${t("admin.pricing.no_cost")}`}
                  {r.quote.rate && r.quote.cost_currency !== "UZS" ? ` × ${r.quote.rate}` : ""}
                  {r.quote.cost_tiyin !== null ? ` = ${f.money(r.quote.cost_tiyin)}` : ""}
                </p>
                <p className="mt-1 text-sm">
                  <b className="tabular-nums">{f.money(r.quote.price)}</b>
                  {r.old_price ? (
                    <s className="ml-1.5 text-xs text-muted">{f.money(r.old_price)}</s>
                  ) : null}
                  {r.quote.profit !== null && (
                    <span
                      className={clsx(
                        "ml-2 text-xs tabular-nums",
                        r.quote.unprofitable ? "text-danger" : "text-success",
                      )}
                    >
                      {f.money(r.quote.profit)} · {r.quote.profit_percent?.toFixed(1)}%
                    </span>
                  )}
                </p>
                <div className="mt-1 flex flex-wrap gap-1.5">
                  <Badge tone={r.quote.mode === "manual" ? "neutral" : "accent"}>
                    {r.quote.mode === "manual"
                      ? t("admin.pricing.mode_manual")
                      : `+${r.quote.markup}% · ${t(`admin.pricing.src_${r.quote.markup_source}`)}`}
                  </Badge>
                  {r.quote.unprofitable && (
                    <Badge tone="danger">{t("admin.pricing.unprofitable")}</Badge>
                  )}
                  {!r.available && <Badge tone="danger">{t("admin.pricing.unavailable")}</Badge>}
                  {r.price_updated_at && (
                    <span className="text-[11px] text-muted">{f.dateTime(r.price_updated_at)}</span>
                  )}
                </div>
              </button>
              <button
                aria-label={t("admin.pricing.history")}
                onClick={() => setHistory(r)}
                className="grid size-9 place-items-center rounded-xl text-muted active:bg-surface-2"
              >
                <History className="size-4" />
              </button>
            </Card>
          ))}
        </div>
      )}
      {editing && (
        <PriceSheet
          key={editing.id}
          row={editing}
          onClose={() => setEditing(null)}
          onSaved={refresh}
        />
      )}
      {history && <HistorySheet key={history.id} row={history} onClose={() => setHistory(null)} />}
    </>
  );
}

function PriceSheet({
  row,
  onClose,
  onSaved,
}: {
  row: PricingRow;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useTranslation();
  const f = useFormat();
  const pick = usePick();
  const toast = useToast();
  const onError = useApiError();
  const own = row.delivery_type !== "bitrefill";
  const [input, setInput] = useState<PriceInput>({
    mode: row.quote.mode,
    price: row.quote.price,
    old_price: row.old_price,
    cost_currency: row.quote.cost_currency === "USD" ? "USD" : "UZS",
  });
  const [markup, setMarkup] = useState(
    row.product_markup === null ? "" : String(row.product_markup),
  );
  const [cost, setCost] = useState(own ? (row.quote.cost ?? "") : "");
  const [preview, setPreview] = useState<Quote | null>(row.quote);

  const body = (): PriceInput => ({
    mode: input.mode,
    ...(input.mode === "manual" ? { price: input.price } : {}),
    ...(markup.trim() === "" ? { clear_markup: true } : { markup_percent: num(markup) }),
    ...(input.old_price ? { old_price: input.old_price } : { clear_old_price: true }),
    ...(own
      ? cost.trim() === ""
        ? { clear_cost: true }
        : { cost: cost.trim(), cost_currency: input.cost_currency }
      : {}),
  });
  const key = JSON.stringify([input, markup, cost]);
  useEffect(() => {
    const id = setTimeout(() => {
      adminApi
        .previewPrice(row.id, body())
        .then(setPreview)
        .catch(() => setPreview(null));
    }, 300);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, row]);

  const save = useMutation({
    mutationFn: () => adminApi.savePrice(row.id, body()),
    onSuccess: () => {
      haptic.success();
      toast(t("admin.saved"), "success");
      onSaved();
      onClose();
    },
    onError,
  });

  return (
    <Sheet open onClose={onClose} title={pick(row.name)}>
      {
        <div className="space-y-4">
          <Segmented
            value={input.mode ?? "markup"}
            onChange={(mode) => setInput({ ...input, mode })}
            options={[
              { value: "markup", label: t("admin.pricing.mode_markup") },
              { value: "manual", label: t("admin.pricing.mode_manual") },
            ]}
          />
          {own && (
            <div className="grid grid-cols-[1fr_6rem] gap-2">
              <Field label={t("admin.pricing.cost")}>
                <TextInput
                  inputMode="decimal"
                  value={cost}
                  onChange={(e) => setCost(e.target.value)}
                />
              </Field>
              <Field label=" ">
                <Select
                  value={input.cost_currency ?? "UZS"}
                  onChange={(v) => setInput({ ...input, cost_currency: v as "USD" | "UZS" })}
                  options={[
                    { value: "UZS", label: "so'm" },
                    { value: "USD", label: "USD" },
                  ]}
                />
              </Field>
            </div>
          )}
          {input.mode === "manual" ? (
            <Field label={t("admin.pricing.price")}>
              <MoneyInput
                value={input.price ?? null}
                onChange={(price) => setInput({ ...input, price })}
              />
            </Field>
          ) : (
            <Field label={t("admin.pricing.markup")} hint={t("admin.pricing.markup_hint")}>
              <TextInput
                inputMode="decimal"
                placeholder={`${row.quote.markup_source === "product" ? "" : row.quote.markup}`}
                value={markup}
                onChange={(e) => setMarkup(e.target.value)}
              />
            </Field>
          )}
          <Field label={t("admin.pricing.old_price")}>
            <MoneyInput
              value={input.old_price ?? null}
              onChange={(old_price) => setInput({ ...input, old_price })}
            />
          </Field>
          <Card className="space-y-1 text-sm">
            {preview ? (
              <>
                <p>
                  {t("admin.pricing.cost")}:{" "}
                  <b>{preview.cost_tiyin !== null ? f.money(preview.cost_tiyin) : "—"}</b>
                </p>
                <p>
                  {t("admin.pricing.price")}: <b>{f.money(preview.price)}</b>
                </p>
                {preview.profit !== null && (
                  <p className={preview.unprofitable ? "text-danger" : "text-success"}>
                    {t("admin.pricing.profit")}: <b>{f.money(preview.profit)}</b> (
                    {preview.profit_percent?.toFixed(1)}%)
                  </p>
                )}
                {preview.min_price !== null && (
                  <p className="text-xs text-muted">
                    {t("admin.pricing.min_price", { price: f.money(preview.min_price) })}
                  </p>
                )}
                {preview.problem && (
                  <p className="text-xs text-danger">{t(`errors.pricing_${preview.problem}`)}</p>
                )}
              </>
            ) : (
              <p className="text-muted">—</p>
            )}
          </Card>
          <Button
            block
            size="lg"
            variant="success"
            loading={save.isPending}
            onClick={() => save.mutate()}
          >
            {t("admin.save")}
          </Button>
        </div>
      }
    </Sheet>
  );
}

function HistorySheet({ row, onClose }: { row: PricingRow; onClose: () => void }) {
  const { t } = useTranslation();
  const f = useFormat();
  const pick = usePick();
  const items = useQuery({
    queryKey: adminKeys.priceHistory(row.id),
    queryFn: () => adminApi.priceHistory(row.id),
  });
  return (
    <Sheet open onClose={onClose} title={pick(row.name)}>
      {items.isPending ? (
        <ListSkeleton rows={3} />
      ) : items.data?.length ? (
        <div className="space-y-2">
          {items.data.map((h) => (
            <div key={h.id} className="border-b border-line pb-2 text-sm last:border-0">
              <p>
                {h.old_price !== null ? `${f.money(h.old_price)} → ` : ""}
                <b>{f.money(h.price)}</b>
              </p>
              <p className="text-xs text-muted">
                {f.dateTime(h.created_at)} ·{" "}
                {t(`admin.pricing.reason_${h.reason}`, { defaultValue: h.reason })}
                {h.admin_id ? ` · ${h.admin_id}` : ""}
                {h.cost ? ` · ${h.cost} ${h.cost_currency}` : ""}
                {h.rate ? ` × ${h.rate}` : ""}
              </p>
            </div>
          ))}
        </div>
      ) : (
        <p className="text-sm text-muted">{t("admin.pricing.no_history")}</p>
      )}
    </Sheet>
  );
}

/** Exchange rate and global pricing rules (super admin, saved in settings). */
function RatesPanel() {
  const { t } = useTranslation();
  const f = useFormat();
  const toast = useToast();
  const onError = useApiError();
  const qc = useQueryClient();
  const settings = useQuery({ queryKey: adminKeys.settings, queryFn: adminApi.settings });
  const pricing = useQuery({ queryKey: adminKeys.pricing, queryFn: adminApi.pricing });
  const [draft, setDraft] = useState<Partial<RuntimeSettings>>({});
  const value = <K extends keyof RuntimeSettings>(k: K): RuntimeSettings[K] | undefined =>
    draft[k] ?? settings.data?.[k];
  const set = (patch: Partial<RuntimeSettings>) => setDraft({ ...draft, ...patch });
  const after = () => {
    void qc.invalidateQueries({ queryKey: adminKeys.settings });
    void qc.invalidateQueries({ queryKey: adminKeys.pricing });
  };
  const save = useMutation({
    mutationFn: () => adminApi.updateSettings(draft),
    onSuccess: () => {
      haptic.success();
      toast(t("admin.saved"), "success");
      setDraft({});
      after();
    },
    onError,
  });
  const refreshRates = useMutation({
    mutationFn: adminApi.refreshRates,
    onSuccess: after,
    onError,
  });
  const rates = pricing.data?.rates;
  const n = (k: NumKey) => String(value(k) ?? "");
  const setNum = (k: NumKey) => (e: { target: { value: string } }) =>
    set({ [k]: num(e.target.value) ?? 0 });

  return (
    <section className="mb-6 space-y-3">
      <SectionTitle>{t("admin.pricing.rate_title")}</SectionTitle>
      <Card className="space-y-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="text-2xl font-extrabold tabular-nums">
              1 $ = {rates?.rates.USD ? Number(rates.rates.USD).toLocaleString() : "—"} so'm
            </p>
            <p className="text-xs text-muted">
              {rates
                ? `${t(`admin.pricing.source_${rates.source}`)}${rates.rate_date ? ` · ${rates.rate_date}` : ""}${
                    rates.updated_at ? ` · ${f.dateTime(rates.updated_at)}` : ""
                  }`
                : ""}
            </p>
          </div>
          <Button
            size="sm"
            variant="secondary"
            icon={RefreshCw}
            loading={refreshRates.isPending}
            onClick={() => refreshRates.mutate()}
          >
            {t("admin.pricing.refresh_now")}
          </Button>
        </div>
        <div className="flex items-center justify-between">
          <span className="text-sm font-medium">{t("admin.pricing.fx_manual")}</span>
          <Toggle
            checked={value("fx_mode") === "manual"}
            onChange={(on) => set({ fx_mode: on ? "manual" : "auto" })}
            label={t("admin.pricing.fx_manual")}
          />
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          {value("fx_mode") === "manual" && (
            <Field label={t("admin.pricing.manual_rate")}>
              <TextInput
                inputMode="decimal"
                value={String(value("fx_manual_rates")?.USD ?? "")}
                onChange={(e) => set({ fx_manual_rates: { USD: num(e.target.value) ?? 0 } })}
              />
            </Field>
          )}
          <Field label={t("admin.pricing.buffer")} hint={t("admin.pricing.buffer_hint")}>
            <TextInput
              inputMode="decimal"
              value={n("fx_buffer_percent")}
              onChange={setNum("fx_buffer_percent")}
            />
          </Field>
          <Field label={t("admin.pricing.default_markup")}>
            <TextInput
              inputMode="decimal"
              value={n("default_markup_percent")}
              onChange={setNum("default_markup_percent")}
            />
          </Field>
          <Field label={t("admin.pricing.rounding")}>
            <Select
              value={n("price_rounding")}
              onChange={(v) => set({ price_rounding: Number(v) })}
              options={[0, 100, 500, 1000].map((v) => ({
                value: String(v),
                label: v ? `${v}` : "—",
              }))}
            />
          </Field>
          <Field label={t("admin.pricing.ending")} hint={t("admin.pricing.ending_hint")}>
            <TextInput
              inputMode="numeric"
              value={n("price_ending")}
              onChange={setNum("price_ending")}
            />
          </Field>
          <Field label={t("admin.pricing.min_profit_uzs")}>
            <TextInput
              inputMode="numeric"
              value={n("min_profit_uzs")}
              onChange={setNum("min_profit_uzs")}
            />
          </Field>
          <Field label={t("admin.pricing.min_profit_percent")}>
            <TextInput
              inputMode="decimal"
              value={n("min_profit_percent")}
              onChange={setNum("min_profit_percent")}
            />
          </Field>
          <Field label={t("admin.pricing.sync_minutes")}>
            <TextInput
              inputMode="numeric"
              value={n("bitrefill_sync_minutes")}
              onChange={setNum("bitrefill_sync_minutes")}
            />
          </Field>
          <Field label={t("admin.pricing.tolerance")} hint={t("admin.pricing.tolerance_hint")}>
            <TextInput
              inputMode="decimal"
              value={n("cost_tolerance_percent")}
              onChange={setNum("cost_tolerance_percent")}
            />
          </Field>
        </div>
        <div className="flex items-center justify-between">
          <span className="text-sm font-medium">{t("admin.pricing.hide_unavailable")}</span>
          <Toggle
            checked={Boolean(value("unavailable_hidden"))}
            onChange={(unavailable_hidden) => set({ unavailable_hidden })}
            label={t("admin.pricing.hide_unavailable")}
          />
        </div>
        <Button
          block
          variant="success"
          disabled={Object.keys(draft).length === 0}
          loading={save.isPending}
          onClick={() => save.mutate()}
        >
          {t("admin.save")}
        </Button>
      </Card>
    </section>
  );
}
