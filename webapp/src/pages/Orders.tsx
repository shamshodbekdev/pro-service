import { useInfiniteQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Receipt } from "lucide-react";
import { PageHeader } from "@/components/Layout";
import { BrandLogo } from "@/components/brand";
import { Button, Chip, Empty, ErrorState, ListSkeleton } from "@/components/ui";
import { keys } from "@/hooks/queries";
import { useFormat } from "@/hooks/useFormat";
import { api } from "@/lib/api";

import { StatusBadge } from "./Order";

const FILTERS = ["all", "delivered", "pending", "cancelled"] as const;

export function OrdersPage() {
  const { t } = useTranslation();
  const f = useFormat();
  const navigate = useNavigate();
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>("all");
  const list = useInfiniteQuery({
    queryKey: keys.orders(filter),
    queryFn: ({ pageParam }) => api.orders(filter, pageParam),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.page < last.pages ? last.page + 1 : undefined),
  });

  return (
    <>
      <PageHeader title={t("orders.title")} />
      <div className="no-scrollbar -mx-4 mb-4 flex gap-2 overflow-x-auto px-4">
        {FILTERS.map((name) => (
          <Chip key={name} active={filter === name} onClick={() => setFilter(name)}>
            {t(`orders.filter.${name}`)}
          </Chip>
        ))}
      </div>
      {list.isPending ? (
        <ListSkeleton />
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      ) : list.data.pages[0]?.total === 0 ? (
        <Empty
          icon={Receipt}
          title={t("orders.empty")}
          hint={t("orders.empty_hint")}
          action={
            <Button onClick={() => void navigate({ to: "/" })}>{t("orders.to_catalog")}</Button>
          }
        />
      ) : (
        <div className="space-y-2.5">
          {list.data.pages
            .flatMap((p) => p.items)
            .map((o) => (
              <Link
                key={o.id}
                to="/order/$orderId"
                params={{ orderId: String(o.id) }}
                className="flex items-center gap-3 rounded-card border border-line bg-surface p-3 active:bg-surface-2"
              >
                <BrandLogo
                  service={o.product.service}
                  name={o.product.service_name}
                  imageUrl={o.product.image_url}
                />
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold">{o.product_name}</p>
                  <p className="mt-0.5 text-xs text-muted">
                    {o.public_id} · {f.date(o.created_at)}
                  </p>
                  <div className="mt-1">
                    <StatusBadge status={o.status} />
                  </div>
                </div>
                <p className="shrink-0 font-bold">{f.money(o.total)}</p>
              </Link>
            ))}
          {list.hasNextPage && (
            <Button
              variant="secondary"
              block
              loading={list.isFetchingNextPage}
              onClick={() => void list.fetchNextPage()}
            >
              {t("common.more")}
            </Button>
          )}
        </div>
      )}
    </>
  );
}
