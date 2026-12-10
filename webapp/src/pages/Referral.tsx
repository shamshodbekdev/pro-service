import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { useTranslation } from "react-i18next";

import { Copy, Link2, Medal, Share2, ShoppingBag, UserPlus } from "lucide-react";
import { PageHeader } from "@/components/Layout";
import { Button, Card, ErrorState, SectionTitle, Skeleton } from "@/components/ui";
import { keys } from "@/hooks/queries";
import { useCopy } from "@/hooks/useCopy";
import { useFormat } from "@/hooks/useFormat";
import { api } from "@/lib/api";
import { openLink } from "@/lib/telegram";

const PLACE_TONES = [
  "bg-amber-400/20 text-amber-500",
  "bg-slate-400/20 text-slate-400",
  "bg-orange-400/20 text-orange-500",
];

function Place({ place }: { place: number }) {
  return (
    <span
      className={`grid size-9 shrink-0 place-items-center rounded-xl text-sm font-extrabold ${
        PLACE_TONES[place - 1] ?? "bg-surface-2 text-muted"
      }`}
    >
      {place <= 3 ? <Medal className="size-5" /> : place}
    </span>
  );
}

export function ReferralPage() {
  const { t } = useTranslation();
  const f = useFormat();
  const copy = useCopy();
  const ref = useQuery({ queryKey: keys.referral, queryFn: api.referral });
  if (ref.isError) return <ErrorState error={ref.error} onRetry={() => void ref.refetch()} />;
  if (ref.isPending) return <Skeleton className="h-96" />;
  const r = ref.data;
  const share = () =>
    openLink(
      `https://t.me/share/url?url=${encodeURIComponent(r.link)}&text=${encodeURIComponent(t("referral.share_text"))}`,
    );

  return (
    <div className="space-y-5">
      <PageHeader
        title={r.contest?.title ?? t("referral.title")}
        subtitle={
          r.contest
            ? t("referral.ends", { date: f.date(r.contest.ends_at) })
            : t("referral.no_contest")
        }
      />
      <div className="grid grid-cols-3 gap-2.5 text-center">
        {(
          [
            [t("referral.my_points"), r.my_points],
            [t("referral.my_place"), r.my_place ?? "—"],
            [t("referral.invited"), r.invited],
          ] as const
        ).map(([label, value]) => (
          <Card key={label} className="p-3">
            <p className="text-2xl font-extrabold">{value}</p>
            <p className="mt-0.5 text-[11px] text-muted">{label}</p>
          </Card>
        ))}
      </div>
      <Card>
        <p className="mb-2 flex items-center gap-2 text-sm font-semibold">
          <Link2 className="size-4 text-accent" />
          {t("referral.your_link")}
        </p>
        <p className="truncate rounded-xl bg-surface-2 px-3 py-2.5 font-mono text-sm">{r.link}</p>
        <div className="mt-3 grid grid-cols-2 gap-2">
          <Button variant="secondary" icon={Copy} onClick={() => void copy(r.link)}>
            {t("common.copy")}
          </Button>
          <Button icon={Share2} onClick={share}>
            {t("common.share")}
          </Button>
        </div>
      </Card>
      <Card>
        <p className="mb-2 text-sm font-semibold">{t("referral.rules")}</p>
        <p className="text-sm text-muted">
          <UserPlus className="mr-1.5 inline size-4 align-[-3px] text-accent" />
          {t("referral.rule_registration", { count: r.points_registration })}
        </p>
        <p className="mt-1 text-sm text-muted">
          <ShoppingBag className="mr-1.5 inline size-4 align-[-3px] text-accent" />
          {t("referral.rule_purchase", { count: r.points_purchase })}
        </p>
      </Card>
      {r.contest && r.contest.prizes.length > 0 && (
        <section>
          <SectionTitle>{t("referral.prizes")}</SectionTitle>
          <div className="space-y-2">
            {r.contest.prizes.map((p) => (
              <Card key={p.place} className="flex items-center gap-3 p-3">
                <Place place={p.place} />
                <span className="font-medium">{p.title}</span>
              </Card>
            ))}
          </div>
        </section>
      )}
      <section>
        <SectionTitle>{t("referral.leaderboard")}</SectionTitle>
        {r.leaderboard.length === 0 ? (
          <p className="text-sm text-muted">{t("referral.no_leaders")}</p>
        ) : (
          <Card className="p-2">
            {r.leaderboard.map((e) => (
              <div
                key={e.place}
                className={clsx(
                  "flex items-center gap-3 rounded-xl px-3 py-2.5",
                  e.is_me && "bg-accent-soft",
                )}
              >
                <Place place={e.place} />
                <span className="flex-1 truncate">
                  {e.name}
                  {e.is_me && <span className="text-muted"> ({t("referral.you")})</span>}
                </span>
                <span className="font-bold">{e.points}</span>
              </div>
            ))}
          </Card>
        )}
      </section>
    </div>
  );
}
