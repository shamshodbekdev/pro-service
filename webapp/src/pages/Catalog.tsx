import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { PageHeader } from "@/components/Layout";
import { ProductRow } from "@/components/ProductCard";
import { Button, Chip, Empty, ErrorState, ListSkeleton } from "@/components/ui";
import { keys } from "@/hooks/queries";
import { api } from "@/lib/api";

const SORTS = ["position", "popular", "price_asc", "price_desc", "new"] as const;
type Sort = (typeof SORTS)[number];

export function ProductList({
  query,
}: {
  query: Record<string, string | number | boolean | undefined>;
}) {
  const { t } = useTranslation();
  const [sort, setSort] = useState<Sort>("position");
  const params = { ...query, sort };
  const list = useInfiniteQuery({
    queryKey: keys.products(params),
    queryFn: ({ pageParam }) => api.products({ ...params, page: pageParam, per_page: 20 }),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.page < last.pages ? last.page + 1 : undefined),
  });

  return (
    <>
      <div className="no-scrollbar -mx-4 mb-4 flex gap-2 overflow-x-auto px-4">
        {SORTS.map((s) => (
          <Chip key={s} active={s === sort} onClick={() => setSort(s)}>
            {t(`catalog.sort.${s}`)}
          </Chip>
        ))}
      </div>
      {list.isPending ? (
        <ListSkeleton rows={6} />
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      ) : list.data.pages[0]?.total === 0 ? (
        <Empty icon="🔎" title={t("catalog.no_results")} hint={t("catalog.no_results_hint")} />
      ) : (
        <div className="space-y-2.5">
          {list.data.pages
            .flatMap((p) => p.items)
            .map((p) => (
              <ProductRow key={p.id} product={p} />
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

export function CategoryPage({ categoryId }: { categoryId: number }) {
  const categories = useQuery({ queryKey: keys.categories, queryFn: api.categories });
  const category = categories.data?.find((c) => c.id === categoryId);
  return (
    <>
      <PageHeader title={category ? `${category.emoji} ${category.name}` : "…"} />
      <ProductList query={{ category_id: categoryId }} />
    </>
  );
}

export function SearchPage({ initial }: { initial?: string }) {
  const { t } = useTranslation();
  const [value, setValue] = useState(initial ?? "");
  const [query, setQuery] = useState(initial ?? "");
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    input.current?.focus();
  }, []);
  useEffect(() => {
    const id = window.setTimeout(() => setQuery(value.trim()), 300);
    return () => window.clearTimeout(id);
  }, [value]);

  return (
    <>
      <div className="mb-4 flex h-12 items-center gap-3 rounded-2xl border border-line bg-surface px-4">
        <span>🔎</span>
        <input
          ref={input}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder={t("home.search")}
          maxLength={64}
          enterKeyHint="search"
          className="h-full flex-1 bg-transparent outline-none placeholder:text-muted"
        />
        {value && (
          <button
            onClick={() => setValue("")}
            className="text-muted"
            aria-label={t("common.close")}
          >
            ✕
          </button>
        )}
      </div>
      <ProductList query={{ q: query || undefined }} />
    </>
  );
}
