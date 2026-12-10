import { useTranslation } from "react-i18next";

import {} from "lucide-react";
import { useConfig } from "@/hooks/queries";
import { close, openLink } from "@/lib/telegram";

import { Button, Sheet } from "./ui";

/** Registration (name + own phone) lives in the bot, so the Mini App sends the user there. */
export function RegisterSheet({
  open,
  onClose,
  payload,
}: {
  open: boolean;
  onClose: () => void;
  payload?: string;
}) {
  const { t } = useTranslation();
  const config = useConfig();
  const bot = config.data?.bot_username;
  return (
    <Sheet open={open} onClose={onClose} title={t("gate.title")}>
      <p className="text-[15px] text-muted">{t("gate.text")}</p>
      <Button
        className="mt-5"
        size="lg"
        block
        disabled={!bot}
        onClick={() => {
          if (!bot) return;
          openLink(`https://t.me/${bot}${payload ? `?start=${payload}` : ""}`);
          close();
        }}
      >
        {t("gate.open_bot")}
      </Button>
    </Sheet>
  );
}
