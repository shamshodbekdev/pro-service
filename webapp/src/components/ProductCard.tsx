import { Link } from "@tanstack/react-router";
import { Flame, Star } from "lucide-react";
import { useTranslation } from "react-i18next";

import { useFormat } from "@/hooks/useFormat";
import type { Product } from "@/lib/types";

import { BrandLogo } from "./brand";
import { Badge } from "./ui";

export function ProductRow({ product }: { product: Product }) {
  const { t } = useTranslation();
  const f = useFormat();
  return (
    <Link
      to="/product/$productId"
      params={{ productId: String(product.id) }}
      className="flex items-center gap-3 rounded-card border border-line bg-surface p-3 shadow-card transition active:scale-[0.99]"
    >
      <BrandLogo
        service={product.service}
        name={product.service_name}
        imageUrl={product.image_url}
      />
      <div className="min-w-0 flex-1">
        <p className="line-clamp-2 leading-snug font-semibold">{product.name}</p>
        <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
          <span>{f.duration(product.duration_days)}</span>
          {product.rating !== null && (
            <span className="inline-flex items-center gap-0.5">
              <Star className="size-3 fill-warning text-warning" />
              {product.rating.toFixed(1)}
            </span>
          )}
          {product.is_popular && (
            <span className="inline-flex items-center gap-0.5 text-warning">
              <Flame className="size-3" />
              {t("catalog.popular_badge")}
            </span>
          )}
          {!product.in_stock && <Badge tone="danger">{t("catalog.out_of_stock")}</Badge>}
        </div>
      </div>
      <div className="shrink-0 text-right">
        <p className="text-[15px] font-bold whitespace-nowrap">{f.money(product.price)}</p>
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
      className="flex w-[152px] shrink-0 flex-col rounded-card border border-line bg-surface p-3 shadow-card transition active:scale-[0.98]"
    >
      <div className="flex items-start justify-between">
        <BrandLogo
          service={product.service}
          name={product.service_name}
          imageUrl={product.image_url}
        />
        {product.discount_percent > 0 && <Badge tone="success">−{product.discount_percent}%</Badge>}
      </div>
      <p className="mt-3 line-clamp-2 min-h-10 text-sm leading-5 font-semibold">{product.name}</p>
      <p className="mt-0.5 text-xs text-muted">{f.duration(product.duration_days)}</p>
      <p className="mt-2 font-bold">{f.money(product.price)}</p>
    </Link>
  );
}
