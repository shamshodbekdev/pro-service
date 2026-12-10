import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { LayoutGrid, Search, SearchX, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { categoryIcon } from "@/lib/brands";
import { PageHeader } from "@/components/Layout";
import { ProductRow } from "@/components/ProductCard";
import { Button, Chip, Empty, ErrorState, ListSkeleton } from "@/components/ui";
import { keys } from "@/hooks/queries";
import { api } from "@/lib/api";

const SORTS = ["position", "popular", "price_asc", "price_desc", "new"] as const;
type Sort = (typeof SORTS)[number];

export interface CatalogSearch {
  category?: number;
  q?: string;
  focus?: boolean;
}

export function CatalogPage({ search }: { search: CatalogSearch }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [value, setValue] = useState(search.q ?? "");
  const [sort, setSort] = useState<Sort>("position");
  const input = useRef<HTMLInputElement>(null);
  const categories = useQuery({ queryKey: keys.categories, queryFn: api.categories });

  useEffect(() => {
    if (search.focus) input.current?.focus();
  }, [search.focus]);

  // Debounced search kept in the URL, so back/forward restores it.
  useEffect(() => {
    const id = window.setTimeout(() => {
      const q = value.trim() || undefined;
      if (q !== search.q)
        void navigate({ to: "/catalog", search: { category: search.category, q }, replace: true });
    }, 300);
    return () => window.clearTimeout(id);
  }, [value, search.q, search.category, navigate]);

  const params = { category_id: search.category, q: search.q, sort };
  const list = useInfiniteQuery({
    queryKey: keys.products(params),
    queryFn: ({ pageParam }) => api.products({ ...params, page: pageParam, per_page: 20 }),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.page < last.pages ? last.page + 1 : undefined),
  });

  const pick = (category?: number) =>
    void navigate({ to: "/catalog", search: { category, q: search.q }, replace: true });

  return (
    <>
      <PageHeader title={t("catalog.title")} />
      <div className="mb-3 flex h-12 items-center gap-3 rounded-xl border border-line bg-surface px-4 shadow-card focus-within:border-accent">
        <Search className="size-[18px] text-muted" />
        <input
          ref={input}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder={t("home.search")}
          maxLength={64}
          enterKeyHint="search"
          className="h-full min-w-0 flex-1 bg-transparent outline-none placeholder:text-muted"
        />
        {value && (
          <button
            onClick={() => setValue("")}
            className="text-muted"
            aria-label={t("common.close")}
          >
            <X className="size-[18px]" />
          </button>
        )}
      </div>

      <div className="no-scrollbar -mx-4 mb-2 flex gap-2 overflow-x-auto px-4 py-1">
        <Chip
          active={search.category === undefined}
          icon={LayoutGrid}
          onClick={() => pick(undefined)}
        >
          {t("common.all")}
        </Chip>
        {categories.data?.map((c) => (
          <Chip
            key={c.id}
            active={search.category === c.id}
            icon={categoryIcon(c.slug)}
            onClick={() => pick(c.id)}
          >
            {c.name}
          </Chip>
        ))}
      </div>
      <div className="no-scrollbar -mx-4 mb-4 flex gap-1 overflow-x-auto px-4">
        {SORTS.map((s) => (
          <button
            key={s}
            onClick={() => setSort(s)}
            className={`h-8 shrink-0 rounded-lg px-3 text-[13px] font-semibold transition ${
              s === sort ? "bg-surface-2 text-text" : "text-muted"
            }`}
          >
            {t(`catalog.sort.${s}`)}
          </button>
        ))}
      </div>

      {list.isPending ? (
        <ListSkeleton rows={6} />
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      ) : list.data.pages[0]?.total === 0 ? (
        <Empty icon={SearchX} title={t("catalog.no_results")} hint={t("catalog.no_results_hint")} />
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
