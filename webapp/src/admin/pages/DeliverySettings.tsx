import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Link2Off, Search } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Badge, Button, Card, ErrorState, ListSkeleton } from "@/components/ui";
import { useFormat } from "@/hooks/useFormat";

import {
  adminApi,
  adminKeys,
  type BitrefillProduct,
  type DeliveryType,
  type ProductPatch,
} from "../api";
import { Field, Segmented, TextInput } from "../common";

const TYPES: DeliveryType[] = ["stock", "bitrefill", "manual"];

export type DeliveryDraft = Pick<
  ProductPatch,
  | "delivery_type"
  | "bitrefill_product_id"
  | "bitrefill_package_id"
  | "bitrefill_value"
  | "bitrefill_name"
  | "bitrefill_cost"
  | "bitrefill_currency"
>;

/** Delivery type per product and, for Bitrefill, the linked catalog item. */
export function DeliveryCard({
  draft,
  price,
  set,
}: {
  draft: DeliveryDraft;
  price: number;
  set: (patch: DeliveryDraft) => void;
}) {
  const { t } = useTranslation();
  const type = draft.delivery_type ?? "stock";
  return (
    <Card className="space-y-4">
      <Field label={t("admin.products.delivery_type")} hint={t(`admin.delivery.${type}_hint`)}>
        <Segmented
          value={type}
          onChange={(delivery_type) => set({ delivery_type })}
          options={TYPES.map((d) => ({ value: d, label: t(`admin.delivery.${d}`) }))}
        />
      </Field>
      {type === "bitrefill" && <BitrefillLink draft={draft} price={price} set={set} />}
    </Card>
  );
}

function BitrefillLink({
  draft,
  price,
  set,
}: {
  draft: DeliveryDraft;
  price: number;
  set: (patch: DeliveryDraft) => void;
}) {
  const { t } = useTranslation();
  const f = useFormat();
  const [query, setQuery] = useState("");
  const [country, setCountry] = useState("");
  const [submitted, setSubmitted] = useState<{ q: string; country: string } | null>(null);
  const [picked, setPicked] = useState<BitrefillProduct | null>(null);
  const results = useQuery({
    queryKey: ["admin", "bitrefill-search", submitted],
    queryFn: () =>
      submitted ? adminApi.bitrefillSearch(submitted.q, submitted.country || undefined) : [],
    enabled: submitted !== null,
    staleTime: 5 * 60_000,
  });
  // The linked product's current packages and prices.
  const linkedId = draft.bitrefill_product_id ?? "";
  const linked = useQuery({
    queryKey: ["admin", "bitrefill-product", linkedId],
    queryFn: () => adminApi.bitrefillProduct(linkedId),
    enabled: linkedId !== "" && picked === null,
    staleTime: 5 * 60_000,
    retry: false,
  });
  const current = picked ?? linked.data ?? null;

  const rates = useQuery({ queryKey: adminKeys.pricing, queryFn: adminApi.pricing });
  const rate = Number(rates.data?.rates.rates.USD ?? 0);
  const cost = Number(draft.bitrefill_cost ?? "");
  const costSom =
    rate > 0 && cost > 0 && (draft.bitrefill_currency ?? "USD").toUpperCase() === "USD"
      ? Math.round(cost * rate)
      : null;
  const priceSom = price / 100;

  const choose = (product: BitrefillProduct, pkg: BitrefillProduct["packages"][number]) =>
    set({
      bitrefill_product_id: product.id,
      bitrefill_package_id: pkg.id,
      bitrefill_value: pkg.value,
      bitrefill_name: `${product.name} ${pkg.value} ${product.currency}`.trim(),
      bitrefill_cost: pkg.price ?? "",
      bitrefill_currency: "USD",
    });

  return (
    <div className="space-y-3">
      {draft.bitrefill_product_id ? (
        <div className="rounded-xl border border-success/40 bg-success/8 p-3 text-sm">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="font-semibold">{draft.bitrefill_name ?? draft.bitrefill_product_id}</p>
              <p className="truncate font-mono text-xs text-muted">
                {draft.bitrefill_product_id} · {draft.bitrefill_package_id ?? draft.bitrefill_value}
              </p>
            </div>
            <button
              type="button"
              aria-label={t("admin.bitrefill.unlink")}
              onClick={() => {
                setPicked(null);
                set({
                  bitrefill_product_id: "",
                  bitrefill_package_id: "",
                  bitrefill_value: "",
                  bitrefill_name: "",
                  bitrefill_cost: "",
                  bitrefill_currency: "",
                });
              }}
              className="grid size-8 shrink-0 place-items-center rounded-lg text-danger active:bg-danger/10"
            >
              <Link2Off className="size-4" />
            </button>
          </div>
          <div className="mt-2 grid grid-cols-3 gap-2 text-center">
            <div>
              <p className="text-xs text-muted">{t("admin.bitrefill.cost")}</p>
              <p className="font-bold tabular-nums">
                {draft.bitrefill_cost
                  ? `${draft.bitrefill_cost} ${draft.bitrefill_currency ?? ""}`
                  : "—"}
              </p>
            </div>
            <div>
              <p className="text-xs text-muted">{t("admin.bitrefill.our_price")}</p>
              <p className="font-bold tabular-nums">{f.money(price)}</p>
            </div>
            <div>
              <p className="text-xs text-muted">{t("admin.bitrefill.margin")}</p>
              {costSom === null ? (
                <p className="text-xs text-muted">{t("admin.bitrefill.set_rate")}</p>
              ) : (
                <p
                  className={clsx(
                    "font-bold tabular-nums",
                    priceSom - costSom < 0 ? "text-danger" : "text-success",
                  )}
                >
                  {f.money((priceSom - costSom) * 100)}
                </p>
              )}
            </div>
          </div>
          {current && current.packages.length > 1 && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {current.packages.map((pkg) => (
                <button
                  type="button"
                  key={pkg.id}
                  onClick={() => choose(current, pkg)}
                  className={clsx(
                    "rounded-lg border px-2 py-1 text-xs",
                    pkg.id === draft.bitrefill_package_id
                      ? "border-accent bg-accent-soft text-accent"
                      : "border-line",
                  )}
                >
                  {pkg.value} {current.currency}
                  {pkg.price && <span className="text-muted"> · ${pkg.price}</span>}
                </button>
              ))}
            </div>
          )}
        </div>
      ) : (
        <p className="text-sm text-danger">{t("admin.bitrefill.not_linked")}</p>
      )}

      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (query.trim())
            setSubmitted({ q: query.trim(), country: country.trim().toUpperCase() });
        }}
      >
        <TextInput
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t("admin.bitrefill.search")}
          className="min-w-0 flex-1"
        />
        <TextInput
          value={country}
          onChange={(e) => setCountry(e.target.value.slice(0, 2))}
          placeholder="US"
          className="w-16 text-center uppercase"
          aria-label={t("admin.bitrefill.country")}
        />
        <Button type="submit" variant="secondary" icon={Search} loading={results.isFetching}>
          <span className="sr-only">{t("admin.bitrefill.search")}</span>
        </Button>
      </form>

      {results.isError ? (
        <ErrorState error={results.error} onRetry={() => void results.refetch()} />
      ) : results.isFetching && !results.data ? (
        <ListSkeleton rows={2} />
      ) : (
        results.data && (
          <div className="max-h-96 space-y-2 overflow-y-auto">
            {results.data.length === 0 && (
              <p className="text-sm text-muted">{t("admin.bitrefill.nothing")}</p>
            )}
            {results.data.map((product) => (
              <div key={product.id} className="rounded-xl border border-line p-3">
                <div className="flex items-center gap-2">
                  {product.image && (
                    <img src={product.image} alt="" className="size-8 rounded-lg object-contain" />
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-semibold">{product.name}</p>
                    <p className="truncate font-mono text-xs text-muted">
                      {product.id} · {product.country_code || "—"} · {product.currency}
                    </p>
                  </div>
                  {!product.in_stock && <Badge tone="danger">{t("admin.bitrefill.out")}</Badge>}
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {product.packages.map((pkg) => (
                    <button
                      type="button"
                      key={pkg.id}
                      onClick={() => {
                        setPicked(product);
                        choose(product, pkg);
                      }}
                      className={clsx(
                        "rounded-lg border px-2 py-1 text-xs",
                        pkg.id === draft.bitrefill_package_id
                          ? "border-accent bg-accent-soft text-accent"
                          : "border-line active:bg-surface-2",
                      )}
                    >
                      {pkg.value} {product.currency}
                      {pkg.price && <span className="text-muted"> · ${pkg.price}</span>}
                    </button>
                  ))}
                  {product.packages.length === 0 && product.range && (
                    <p className="text-xs text-muted">
                      {t("admin.bitrefill.range", {
                        min: product.range.min,
                        max: product.range.max,
                        currency: product.currency,
                      })}
                    </p>
                  )}
                </div>
              </div>
            ))}
          </div>
        )
      )}
    </div>
  );
}
