import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";

export function useCopy() {
  const toast = useToast();
  const { t } = useTranslation();
  return async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const el = document.createElement("textarea");
      el.value = text;
      el.style.position = "fixed";
      el.style.opacity = "0";
      document.body.appendChild(el);
      el.select();
      // Fallback for old Android WebViews without the async Clipboard API.
      // eslint-disable-next-line @typescript-eslint/no-deprecated
      document.execCommand("copy");
      el.remove();
    }
    toast(t("common.copied"), "success");
  };
}
