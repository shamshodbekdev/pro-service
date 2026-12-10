import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Ban, Smartphone, UserPlus } from "lucide-react";
import { useConfig, useMe } from "@/hooks/queries";
import { ApiError } from "@/lib/api";
import { close, initData, openLink } from "@/lib/telegram";

import { Button, Empty, ErrorState, Spinner } from "./ui";

function Centered({ children }: { children: ReactNode }) {
  return <div className="flex min-h-[70vh] items-center justify-center">{children}</div>;
}

/** Blocks the app outside Telegram, and for banned users. */
export function AppGate({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const me = useMe();
  if (!initData())
    return (
      <Centered>
        <Empty icon={Smartphone} title={t("gate.outside")} />
      </Centered>
    );
  if (me.isPending)
    return (
      <Centered>
        <Spinner className="size-8 text-accent" />
      </Centered>
    );
  if (me.isError) {
    if (me.error instanceof ApiError && me.error.code === "banned")
      return (
        <Centered>
          <Empty icon={Ban} title={t("gate.banned")} />
        </Centered>
      );
    return (
      <Centered>
        <ErrorState error={me.error} onRetry={() => void me.refetch()} />
      </Centered>
    );
  }
  return <>{children}</>;
}

/** Account pages need a registered user (registration happens in the bot). */
export function RequireRegistered({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const me = useMe();
  const config = useConfig();
  if (me.data?.registered) return <>{children}</>;
  const bot = config.data?.bot_username;
  return (
    <Centered>
      <Empty
        icon={UserPlus}
        title={t("gate.title")}
        hint={t("gate.text")}
        action={
          <Button
            disabled={!bot}
            onClick={() => {
              if (!bot) return;
              openLink(`https://t.me/${bot}?start=register`);
              close();
            }}
          >
            {t("gate.open_bot")}
          </Button>
        }
      />
    </Centered>
  );
}
