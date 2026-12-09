import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { ApiError } from "@/lib/api";

/** Server errors arrive already localized; show them as a toast. */
export function useApiError() {
  const toast = useToast();
  const { t } = useTranslation();
  return (error: unknown) => {
    if (error instanceof ApiError) {
      toast(
        error.code === "network" ? t("common.network") : error.message || t("common.error"),
        "error",
      );
    } else {
      toast(t("common.error"), "error");
    }
  };
}
