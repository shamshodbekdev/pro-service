import { Link } from "@tanstack/react-router";
import clsx from "clsx";
import { useTranslation } from "react-i18next";

import { useFormat } from "@/hooks/useFormat";
import type { Product } from "@/lib/types";

import { Badge } from "./ui";

export function ServiceIcon({
  product,
  size = "md",
}: {
  product: Pick<Product, "emoji" | "image_url" | "service_name">;
  size?: "md" | "lg";
}) {
  return (
    <div
      className={clsx(
        "grid shrink-0 place-items-center overflow-hidden bg-gradient-to-br from-accent/25 to-accent-2/15",
        size === "md" ? "size-14 rounded-2xl text-2xl" : "size-20 rounded-3xl text-4xl",
      )}
    >
      {product.image_url ? (
        <img
          src={product.image_url}
          alt={product.service_name}
          className="size-full object-cover"
          loading="lazy"
        />
      ) : (
        product.emoji
      )}
    </div>
  );
}

export function ProductRow({ product }: { product: Product }) {
  const { t } = useTranslation();
  const f = useFormat();
  return (
    <Link
      to="/product/$productId"
      params={{ productId: String(product.id) }}
      className="flex items-center gap-3 rounded-card border border-line bg-surface p-3 transition active:scale-[0.99] active:bg-surface-2"
    >
      <ServiceIcon product={product} />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <p className="truncate font-semibold">{product.name}</p>
          {product.is_popular && <span className="text-xs">🔥</span>}
        </div>
        <p className="mt-0.5 text-xs text-muted">
          {f.duration(product.duration_days)}
          {product.rating !== null && ` · ★ ${product.rating.toFixed(1)}`}
          {product.sold_count > 0 && ` · ${t("catalog.sold", { count: product.sold_count })}`}
        </p>
        {!product.in_stock && (
          <Badge tone="danger" className="mt-1">
            {t("catalog.out_of_stock")}
          </Badge>
        )}
      </div>
      <div className="shrink-0 text-right">
        <p className="font-bold whitespace-nowrap">{f.money(product.price)}</p>
        {product.old_price !== null && (
          <p className="text-xs text-muted line-through">{f.amount(product.old_price)}</p>
        )}
      </div>
    </Link>
  );
}

export function ProductTile({ product }: { product: Product }) {
  const f = useFormat();
  return (
    <Link
      to="/product/$productId"
      params={{ productId: String(product.id) }}
      className="flex w-40 shrink-0 flex-col rounded-card border border-line bg-surface p-3 transition active:scale-[0.98]"
    >
      <div className="flex items-start justify-between">
        <ServiceIcon product={product} />
        {product.discount_percent > 0 && <Badge tone="success">−{product.discount_percent}%</Badge>}
      </div>
      <p className="mt-3 line-clamp-2 min-h-10 text-sm leading-5 font-semibold">{product.name}</p>
      <p className="mt-0.5 text-xs text-muted">{f.duration(product.duration_days)}</p>
      <p className="mt-2 font-bold">{f.money(product.price)}</p>
    </Link>
  );
}
