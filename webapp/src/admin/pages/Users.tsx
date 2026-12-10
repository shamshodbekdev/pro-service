import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { Ban, Coins, Search, ShieldCheck, UserCheck, Users } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import {
  Badge,
  Button,
  Card,
  Empty,
  ErrorState,
  ListSkeleton,
  Row,
  SectionTitle,
  Sheet,
} from "@/components/ui";
import { useApiError } from "@/hooks/useApiError";
import { useFormat } from "@/hooks/useFormat";
import { confirm } from "@/lib/telegram";

import { adminApi, adminKeys, type UserBrief } from "../api";
import { AdminHeader, Field, Pager, Segmented, TextInput } from "../common";
import { hasRole, useAdminRole } from "../hooks";
import { OrderRow } from "./Orders";

export interface UsersSearch {
  q?: string;
  banned?: boolean;
  page?: number;
}

function Avatar({ name }: { name: string }) {
  const initials = name
    .split(/\s+/)
    .map((w) => w[0] ?? "")
    .join("")
    .slice(0, 2)
    .toUpperCase();
  return (
    <span className="grid size-10 shrink-0 place-items-center rounded-xl gradient-accent text-sm font-bold text-white">
      {initials || "?"}
    </span>
  );
}

export function UsersPage({ search }: { search: UsersSearch }) {
  const { t } = useTranslation();
  const f = useFormat();
  const navigate = useNavigate();
  const [value, setValue] = useState(search.q ?? "");
  const query = { q: search.q, banned: search.banned, page: search.page ?? 1 };
  const list = useQuery({
    queryKey: adminKeys.users(query),
    queryFn: () => adminApi.users(query),
    placeholderData: keepPreviousData,
  });
  const go = (next: UsersSearch) =>
    void navigate({ to: "/admin/users", search: next, replace: true });
  useEffect(() => {
    const id = window.setTimeout(() => {
      const q = value.trim() || undefined;
      if (q !== search.q) go({ banned: search.banned, q });
    }, 350);
    return () => window.clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);

  return (
    <>
      <AdminHeader
        title={t("admin.nav.users")}
        subtitle={list.data ? t("admin.total_n", { count: list.data.total }) : undefined}
      />
      <div className="mb-3 flex h-11 items-center gap-2 rounded-xl border border-line bg-surface px-3 focus-within:border-accent">
        <Search className="size-[18px] text-muted" />
        <input
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder={t("admin.users.search")}
          className="h-full min-w-0 flex-1 bg-transparent outline-none placeholder:text-muted"
        />
      </div>
      <Segmented
        value={search.banned ? "banned" : "all"}
        onChange={(v) => go({ q: search.q, banned: v === "banned" ? true : undefined })}
        options={[
          { value: "all", label: t("common.all") },
          { value: "banned", label: t("admin.users.banned") },
        ]}
      />
      {list.isPending ? (
        <ListSkeleton rows={6} />
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      ) : list.data.items.length === 0 ? (
        <Empty icon={Users} title={t("admin.users.empty")} />
      ) : (
        <>
          <div className="grid gap-2 md:grid-cols-2">
            {list.data.items.map((u) => (
              <UserRow key={u.id} user={u} date={f.date(u.created_at)} />
            ))}
          </div>
          <Pager
            page={list.data.page}
            pages={list.data.pages}
            onPage={(page) => go({ ...search, page })}
          />
        </>
      )}
    </>
  );
}

function UserRow({ user: u, date }: { user: UserBrief; date: string }) {
  const { t } = useTranslation();
  return (
    <Link
      to="/admin/users/$userId"
      params={{ userId: String(u.id) }}
      className="flex items-center gap-3 rounded-card border border-line bg-surface p-3 shadow-card active:scale-[0.99]"
    >
      <Avatar name={u.name} />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-semibold">{u.name}</p>
        <p className="truncate text-xs text-muted">
          {u.username ? `@${u.username} · ` : ""}
          {u.id} · {date}
        </p>
      </div>
      {u.is_banned ? (
        <Badge tone="danger">{t("admin.users.banned_one")}</Badge>
      ) : !u.registered_at ? (
        <Badge>{t("admin.users.guest")}</Badge>
      ) : u.bot_blocked ? (
        <Badge tone="warning">{t("admin.users.blocked_bot")}</Badge>
      ) : null}
    </Link>
  );
}

export function UserDetailPage({ userId }: { userId: number }) {
  const { t } = useTranslation();
  const f = useFormat();
  const toast = useToast();
  const onError = useApiError();
  const qc = useQueryClient();
  const role = useAdminRole();
  const q = useQuery({ queryKey: adminKeys.user(userId), queryFn: () => adminApi.user(userId) });
  const [points, setPoints] = useState(false);
  const [delta, setDelta] = useState("");
  const [note, setNote] = useState("");
  const refresh = () => void qc.invalidateQueries({ queryKey: adminKeys.all });
  const ban = useMutation({
    mutationFn: (banned: boolean) => adminApi.banUser(userId, banned),
    onSuccess: () => {
      refresh();
      toast(t("admin.saved"), "success");
    },
    onError,
  });
  const adjust = useMutation({
    mutationFn: () => adminApi.adjustPoints(userId, Number(delta), note),
    onSuccess: () => {
      refresh();
      setPoints(false);
      setDelta("");
      setNote("");
      toast(t("admin.saved"), "success");
    },
    onError,
  });
  const setRole = useMutation({
    mutationFn: (next: "admin" | "support" | null) => adminApi.setAdmin(userId, next),
    onSuccess: () => {
      refresh();
      toast(t("admin.saved"), "success");
    },
    onError,
  });

  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (q.isPending) return <ListSkeleton rows={4} />;
  const u = q.data;
  const isSuper = u.role === "super_admin";

  return (
    <div className="space-y-5">
      <div className="flex items-center gap-4">
        <Avatar name={u.name} />
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-xl font-extrabold">{u.full_name ?? u.name}</h1>
          <p className="truncate text-sm text-muted">
            {u.username ? `@${u.username} · ` : ""}
            {u.id}
          </p>
        </div>
        {u.role && (
          <Badge tone="accent" icon={ShieldCheck}>
            {t(`admin.roles.${u.role}`)}
          </Badge>
        )}
      </div>
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        {[
          [t("profile.purchases"), String(u.orders)],
          [t("profile.spent"), f.money(u.spent)],
          [t("profile.subscriptions"), String(u.active_subscriptions)],
          [t("profile.points"), String(u.points)],
        ].map(([label, value]) => (
          <div key={label} className="rounded-card border border-line bg-surface p-3 shadow-card">
            <p className="text-xs text-muted">{label}</p>
            <p className="mt-1 text-base font-extrabold whitespace-nowrap">{value}</p>
          </div>
        ))}
      </div>
      <Card>
        <Row label={t("admin.users.phone")} value={u.phone ?? "—"} />
        <Row label={t("admin.users.language")} value={u.language.toUpperCase()} />
        <Row label={t("admin.users.joined")} value={f.dateTime(u.created_at)} />
        <Row
          label={t("admin.users.registered")}
          value={u.registered_at ? f.dateTime(u.registered_at) : "—"}
        />
        <Row
          label={t("admin.users.status")}
          value={
            u.is_banned
              ? t("admin.users.banned_one")
              : u.bot_blocked
                ? t("admin.users.blocked_bot")
                : t("admin.users.active")
          }
        />
      </Card>

      {hasRole(role, "admin") && !isSuper && (
        <div className="grid gap-2 sm:grid-cols-2">
          <Button variant="secondary" icon={Coins} block onClick={() => setPoints(true)}>
            {t("admin.users.points")}
          </Button>
          <Button
            variant={u.is_banned ? "secondary" : "danger"}
            icon={u.is_banned ? UserCheck : Ban}
            block
            loading={ban.isPending}
            onClick={async () => {
              if (
                await confirm(
                  t(u.is_banned ? "admin.users.unban_confirm" : "admin.users.ban_confirm"),
                )
              )
                ban.mutate(!u.is_banned);
            }}
          >
            {t(u.is_banned ? "admin.users.unban" : "admin.users.ban")}
          </Button>
        </div>
      )}

      {hasRole(role, "super_admin") && !isSuper && (
        <section>
          <SectionTitle>{t("admin.users.role")}</SectionTitle>
          <Segmented
            value={u.role ?? "none"}
            onChange={(v) => setRole.mutate(v === "none" ? null : (v as "admin" | "support"))}
            options={[
              { value: "none", label: t("admin.roles.none") },
              { value: "support", label: t("admin.roles.support") },
              { value: "admin", label: t("admin.roles.admin") },
            ]}
          />
        </section>
      )}

      <section>
        <SectionTitle
          action={
            <Link
              to="/admin/orders"
              search={{ q: String(u.id) }}
              className="text-sm font-semibold text-accent"
            >
              {t("home.see_all")}
            </Link>
          }
        >
          {t("admin.users.recent_orders")}
        </SectionTitle>
        {u.recent_orders.length === 0 ? (
          <p className="text-sm text-muted">{t("admin.orders.empty")}</p>
        ) : (
          <div className="space-y-2">
            {u.recent_orders.map((o) => (
              <OrderRow key={o.id} order={o} />
            ))}
          </div>
        )}
      </section>

      <Sheet open={points} onClose={() => setPoints(false)} title={t("admin.users.points")}>
        <div className="space-y-4">
          <Field label={t("admin.users.delta")} hint={t("admin.users.delta_hint")}>
            <TextInput
              inputMode="numeric"
              value={delta}
              onChange={(e) => setDelta(e.target.value.replace(/[^\d-]/g, ""))}
            />
          </Field>
          <Field label={t("admin.orders.note")}>
            <TextInput value={note} maxLength={255} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <Button
            block
            size="lg"
            disabled={!Number(delta)}
            loading={adjust.isPending}
            onClick={() => adjust.mutate()}
          >
            {t("admin.save")}
          </Button>
        </div>
      </Sheet>
    </div>
  );
}
