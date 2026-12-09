/** Thin typed wrapper over telegram-web-app.js; every call degrades gracefully outside Telegram. */

type Haptic = "light" | "medium" | "heavy" | "rigid" | "soft";
type Notice = "error" | "success" | "warning";

interface TgButton {
  show(): void;
  hide(): void;
  onClick(cb: () => void): void;
  offClick(cb: () => void): void;
}

interface TgMainButton extends TgButton {
  setParams(p: {
    text?: string;
    color?: string;
    text_color?: string;
    is_active?: boolean;
    is_visible?: boolean;
    has_shine_effect?: boolean;
  }): void;
  showProgress(leaveActive?: boolean): void;
  hideProgress(): void;
}

interface TgWebApp {
  initData: string;
  initDataUnsafe: {
    user?: { id: number; first_name: string; language_code?: string; photo_url?: string };
    start_param?: string;
  };
  version: string;
  platform: string;
  colorScheme: "light" | "dark";
  themeParams: Record<string, string | undefined>;
  ready(): void;
  expand(): void;
  close(): void;
  isVersionAtLeast(v: string): boolean;
  setHeaderColor?(c: string): void;
  setBackgroundColor?(c: string): void;
  setBottomBarColor?(c: string): void;
  disableVerticalSwipes?(): void;
  enableClosingConfirmation?(): void;
  disableClosingConfirmation?(): void;
  openLink(url: string, opts?: { try_instant_view?: boolean }): void;
  openTelegramLink(url: string): void;
  showConfirm(message: string, cb: (ok: boolean) => void): void;
  showAlert(message: string, cb?: () => void): void;
  BackButton: TgButton;
  MainButton: TgMainButton;
  HapticFeedback: {
    impactOccurred(s: Haptic): void;
    notificationOccurred(s: Notice): void;
    selectionChanged(): void;
  };
  onEvent(e: string, cb: () => void): void;
  offEvent(e: string, cb: () => void): void;
}

declare global {
  interface Window {
    Telegram?: { WebApp?: TgWebApp };
  }
}

export const tg: TgWebApp | undefined = window.Telegram?.WebApp;

/** True only inside a real Telegram client (initData is signed by Telegram). */
export const insideTelegram = Boolean(tg?.initData);

export function initData(): string {
  if (tg?.initData) return tg.initData;
  // Local development only: `VITE_DEV_INIT_DATA` holds a signed initData string.
  return (import.meta.env.VITE_DEV_INIT_DATA as string | undefined) ?? "";
}

export function startParam(): string | undefined {
  return tg?.initDataUnsafe.start_param;
}

export function telegramLanguage(): string | undefined {
  return tg?.initDataUnsafe.user?.language_code;
}

export function boot(): void {
  if (!tg) return;
  tg.ready();
  tg.expand();
  tg.disableVerticalSwipes?.();
  const bg = "#0b0b12";
  try {
    tg.setHeaderColor?.(bg);
    tg.setBackgroundColor?.(bg);
    tg.setBottomBarColor?.(bg);
  } catch {
    /* older clients */
  }
}

export const haptic = {
  tap: () => tg?.HapticFeedback.impactOccurred("light"),
  select: () => tg?.HapticFeedback.selectionChanged(),
  success: () => tg?.HapticFeedback.notificationOccurred("success"),
  error: () => tg?.HapticFeedback.notificationOccurred("error"),
  warn: () => tg?.HapticFeedback.notificationOccurred("warning"),
};

export function confirm(message: string): Promise<boolean> {
  if (!tg?.isVersionAtLeast("6.2")) return Promise.resolve(window.confirm(message));
  return new Promise((resolve) => tg.showConfirm(message, resolve));
}

export function openLink(url: string): void {
  if (url.startsWith("https://t.me/") && tg) tg.openTelegramLink(url);
  else if (tg) tg.openLink(url);
  else window.open(url, "_blank", "noopener");
}

export function close(): void {
  tg?.close();
}
