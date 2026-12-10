import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Megaphone, Star } from "lucide-react";
import { PageHeader } from "@/components/Layout";
import { ReviewSheet } from "@/components/ReviewSheet";
import {
  Button,
  Card,
  Chip,
  Empty,
  ErrorState,
  ListSkeleton,
  SectionTitle,
  Stars,
} from "@/components/ui";
import { keys, useConfig } from "@/hooks/queries";
import { useFormat } from "@/hooks/useFormat";
import { api } from "@/lib/api";
import { openLink } from "@/lib/telegram";
import type { Order } from "@/lib/types";

export function ReviewsPage() {
  const { t } = useTranslation();
  const f = useFormat();
  const config = useConfig();
  const [service, setService] = useState<string | undefined>();
  const [reviewing, setReviewing] = useState<Order | null>(null);
  const services = useQuery({ queryKey: keys.reviewServices, queryFn: api.reviewServices });
  const reviewable = useQuery({ queryKey: keys.reviewable, queryFn: api.reviewable, retry: false });
  const list = useInfiniteQuery({
    queryKey: keys.reviews(service),
    queryFn: ({ pageParam }) => api.reviews(service, pageParam),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.page < last.pages ? last.page + 1 : undefined),
  });
  const rated = (services.data ?? []).filter((s) => s.count > 0);

  return (
    <div className="space-y-5">
      <PageHeader title={t("reviews.title")} />
      {reviewable.data && reviewable.data.length > 0 && (
        <section>
          <SectionTitle>{t("reviews.your_orders")}</SectionTitle>
          <div className="space-y-2">
            {reviewable.data.map((o) => (
              <Card key={o.id} className="flex items-center justify-between gap-3 p-3">
                <span className="truncate font-medium">{o.product_name}</span>
                <Button size="sm" onClick={() => setReviewing(o)}>
                  {t("reviews.write")}
                </Button>
              </Card>
            ))}
          </div>
        </section>
      )}
      {rated.length > 0 && (
        <div className="no-scrollbar -mx-4 flex gap-2 overflow-x-auto px-4">
          <Chip active={!service} onClick={() => setService(undefined)}>
            {t("common.all")}
          </Chip>
          {rated.map((s) => (
            <Chip
              key={s.service}
              active={service === s.service}
              onClick={() => setService(s.service)}
            >
              {s.name} · {s.rating?.toFixed(1)}
            </Chip>
          ))}
        </div>
      )}
      {list.isPending ? (
        <ListSkeleton />
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      ) : list.data.pages[0]?.total === 0 ? (
        <Empty icon={Star} title={t("reviews.empty")} />
      ) : (
        <div className="space-y-2.5">
          {list.data.pages
            .flatMap((p) => p.items)
            .map((r) => (
              <Card key={r.id}>
                <div className="flex items-center justify-between">
                  <span className="font-semibold">{r.author}</span>
                  <Stars value={r.rating} />
                </div>
                <p className="mt-0.5 text-xs text-muted">{r.product_name}</p>
                {r.text && <p className="mt-2 text-sm">{r.text}</p>}
                <p className="mt-2 text-xs text-muted">{f.date(r.created_at)}</p>
              </Card>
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
      {config.data?.reviews_channel_url && (
        <Button variant="secondary" block onClick={() => openLink(config.data.reviews_channel_url)}>
          <Megaphone className="size-[18px]" />
          {t("reviews.channel")}
        </Button>
      )}
      <ReviewSheet order={reviewing} onClose={() => setReviewing(null)} />
    </div>
  );
}
