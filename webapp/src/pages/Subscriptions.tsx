import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { CalendarClock, RefreshCw } from "lucide-react";
import { PageHeader } from "@/components/Layout";
import { BrandLogo } from "@/components/brand";
import {
  Badge,
  Button,
  Card,
  Empty,
  ErrorState,
  ListSkeleton,
  Progress,
  Toggle,
} from "@/components/ui";
import { keys } from "@/hooks/queries";
import { useApiError } from "@/hooks/useApiError";
import { useFormat } from "@/hooks/useFormat";
import { api } from "@/lib/api";
import type { Subscription } from "@/lib/types";

export function SubscriptionsPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const subs = useQuery({ queryKey: keys.subscriptions, queryFn: api.subscriptions });
  return (
    <>
      <PageHeader title={t("subs.title")} />
      {subs.isPending ? (
        <ListSkeleton rows={3} />
      ) : subs.isError ? (
        <ErrorState error={subs.error} onRetry={() => void subs.refetch()} />
      ) : subs.data.length === 0 ? (
        <Empty
          icon={CalendarClock}
          title={t("subs.empty")}
          hint={t("orders.empty_hint")}
          action={
            <Button onClick={() => void navigate({ to: "/" })}>{t("orders.to_catalog")}</Button>
          }
        />
      ) : (
        <div className="space-y-3">
          {subs.data.map((s) => (
            <SubscriptionCard key={s.id} sub={s} />
          ))}
        </div>
      )}
    </>
  );
}

function SubscriptionCard({ sub }: { sub: Subscription }) {
  const { t } = useTranslation();
  const f = useFormat();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const onError = useApiError();
  const soon = sub.days_left <= 3;
  const toggle = useMutation({
    mutationFn: (value: boolean) => api.setAutoRenew(sub.id, value),
    onSuccess: (data) => qc.setQueryData(keys.subscriptions, data),
    onError,
  });
  const renew = useMutation({
    mutationFn: () => api.renew(sub.id),
    onSuccess: (order) =>
      void navigate({ to: "/order/$orderId", params: { orderId: String(order.id) } }),
    onError,
  });
  return (
    <Card>
      <div className="flex items-center gap-3">
        <BrandLogo
          service={sub.product.service}
          name={sub.product.service_name}
          imageUrl={sub.product.image_url}
        />
        <div className="min-w-0 flex-1">
          <p className="truncate font-semibold">{sub.product.name}</p>
          <p className="text-xs text-muted">
            {t("subs.expires", { date: f.date(sub.expires_at) })}
          </p>
        </div>
        {soon && <Badge tone="warning">{t("subs.ends_soon")}</Badge>}
      </div>
      <div className="mt-4">
        <div className="mb-1.5 flex justify-between text-xs">
          <span className={soon ? "font-semibold text-warning" : "text-muted"}>
            {t("subs.days_left", { count: sub.days_left })}
          </span>
        </div>
        <Progress value={1 - sub.progress} tone={soon ? "warning" : "accent"} />
      </div>
      {sub.auto_renew_available && (
        <div className="mt-4 flex items-center justify-between gap-3 border-t border-line pt-3">
          <span className="text-sm font-medium">{t("subs.auto_renew")}</span>
          <Toggle
            checked={sub.auto_renew}
            disabled={toggle.isPending}
            onChange={(v) => toggle.mutate(v)}
            label={t("subs.auto_renew")}
          />
        </div>
      )}
      <div className="mt-3">
        <Button
          block
          variant={soon ? "success" : "soft"}
          loading={renew.isPending}
          onClick={() => renew.mutate()}
        >
          <RefreshCw className="size-4" />
          {t("subs.renew")} · {f.money(sub.price)}
        </Button>
      </div>
    </Card>
  );
}
