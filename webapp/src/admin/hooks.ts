import { useTranslation } from "react-i18next";

import { useMe } from "@/hooks/queries";

import type { AdminRole, I18n } from "./api";

const RANK: Record<AdminRole, number> = { support: 1, admin: 2, super_admin: 3 };

export function useAdminRole(): AdminRole | null {
  const me = useMe();
  return me.data?.role ?? null;
}

export function hasRole(role: AdminRole | null, minimum: AdminRole): boolean {
  return role !== null && RANK[role] >= RANK[minimum];
}

export function usePick() {
  const { i18n } = useTranslation();
  const lang = (i18n.resolvedLanguage ?? "uz") as keyof I18n;
  return (value: I18n | null | undefined) =>
    value?.[lang] || value?.uz || value?.ru || value?.en || "";
}
