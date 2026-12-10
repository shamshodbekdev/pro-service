import clsx from "clsx";
import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, Star, WifiOff, type LucideIcon } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { ApiError } from "@/lib/api";
import { haptic } from "@/lib/telegram";

type Variant = "primary" | "secondary" | "ghost" | "danger" | "success" | "soft";

const variants: Record<Variant, string> = {
  primary: "bg-accent text-white shadow-sm shadow-accent/30",
  success: "bg-success text-white shadow-sm shadow-success/30",
  secondary: "bg-surface text-text border border-line",
  soft: "bg-accent-soft text-accent",
  ghost: "bg-transparent text-muted",
  danger: "bg-danger/10 text-danger",
};

export function Button({
  variant = "primary",
  loading = false,
  block = false,
  size = "md",
  icon: Icon,
  className,
  children,
  disabled,
  onClick,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant;
  loading?: boolean;
  block?: boolean;
  size?: "sm" | "md" | "lg";
  icon?: LucideIcon;
}) {
  return (
    <button
      {...rest}
      disabled={disabled ?? loading}
      onClick={(e) => {
        haptic.tap();
        onClick?.(e);
      }}
      className={clsx(
        "relative inline-flex items-center justify-center gap-2 rounded-xl font-semibold whitespace-nowrap transition active:scale-[0.98] disabled:opacity-45 disabled:active:scale-100",
        size === "sm" && "h-9 px-3 text-sm",
        size === "md" && "h-11 px-4 text-[15px]",
        size === "lg" && "h-[52px] px-5 text-base",
        block && "w-full",
        variants[variant],
        className,
      )}
    >
      {loading ? (
        <Spinner className="size-5" />
      ) : (
        <>
          {Icon && <Icon className={size === "sm" ? "size-4" : "size-[18px]"} strokeWidth={2.2} />}
          {children}
        </>
      )}
    </button>
  );
}

export function IconButton({
  icon: Icon,
  label,
  onClick,
  className,
}: {
  icon: LucideIcon;
  label: string;
  onClick: () => void;
  className?: string;
}) {
  return (
    <button
      aria-label={label}
      onClick={() => {
        haptic.tap();
        onClick();
      }}
      className={clsx(
        "grid size-10 place-items-center rounded-xl text-muted transition active:bg-surface-2",
        className,
      )}
    >
      <Icon className="size-5" />
    </button>
  );
}

export function Spinner({ className }: { className?: string }) {
  return (
    <span
      role="status"
      aria-label="loading"
      className={clsx(
        "inline-block animate-spin rounded-full border-2 border-current border-r-transparent",
        className ?? "size-6",
      )}
    />
  );
}

export function Card({
  children,
  className,
  onClick,
}: {
  children: ReactNode;
  className?: string;
  onClick?: () => void;
}) {
  const Tag = onClick ? "button" : "div";
  return (
    <Tag
      onClick={
        onClick
          ? () => {
              haptic.tap();
              onClick();
            }
          : undefined
      }
      className={clsx(
        "block w-full rounded-card border border-line bg-surface p-4 text-left shadow-card",
        onClick && "transition active:scale-[0.99]",
        className,
      )}
    >
      {children}
    </Tag>
  );
}

export function Chip({
  active,
  children,
  icon: Icon,
  onClick,
}: {
  active?: boolean;
  children: ReactNode;
  icon?: LucideIcon;
  onClick?: () => void;
}) {
  return (
    <button
      onClick={() => {
        haptic.select();
        onClick?.();
      }}
      className={clsx(
        "inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full border px-3.5 text-sm font-medium whitespace-nowrap transition",
        active ? "border-transparent bg-accent text-white" : "border-line bg-surface text-muted",
      )}
    >
      {Icon && <Icon className="size-4" />}
      {children}
    </button>
  );
}

export function Badge({
  tone = "neutral",
  children,
  icon: Icon,
  className,
}: {
  tone?: "neutral" | "success" | "warning" | "danger" | "accent";
  children: ReactNode;
  icon?: LucideIcon;
  className?: string;
}) {
  const tones = {
    neutral: "bg-surface-2 text-muted",
    success: "bg-success/12 text-success",
    warning: "bg-warning/14 text-warning",
    danger: "bg-danger/12 text-danger",
    accent: "bg-accent-soft text-accent",
  };
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold",
        tones[tone],
        className,
      )}
    >
      {Icon && <Icon className="size-3.5" strokeWidth={2.4} />}
      {children}
    </span>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return (
    <div className={clsx("relative overflow-hidden rounded-xl bg-surface-2", className)}>
      <div className="absolute inset-0 -translate-x-full animate-[shimmer_1.4s_infinite] bg-gradient-to-r from-transparent via-white/25 to-transparent dark:via-white/5" />
    </div>
  );
}

export function ListSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-2.5">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-[76px]" />
      ))}
    </div>
  );
}

export function SectionTitle({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-3 flex items-center justify-between gap-3">
      <h2 className="text-[17px] font-bold tracking-tight">{children}</h2>
      {action}
    </div>
  );
}

export function Empty({
  icon: Icon,
  title,
  hint,
  action,
}: {
  icon: LucideIcon;
  title: string;
  hint?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center px-6 py-14 text-center">
      <div className="mb-4 grid size-16 place-items-center rounded-2xl bg-accent-soft text-accent">
        <Icon className="size-7" />
      </div>
      <p className="text-base font-semibold">{title}</p>
      {hint && <p className="mt-1 max-w-xs text-sm text-muted">{hint}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const { t } = useTranslation();
  const network = error instanceof ApiError && error.code === "network";
  const message =
    error instanceof ApiError
      ? network
        ? t("common.network")
        : error.message || t("common.error")
      : t("common.error");
  return (
    <Empty
      icon={network ? WifiOff : AlertTriangle}
      title={message}
      action={
        onRetry && (
          <Button variant="secondary" onClick={onRetry}>
            {t("common.retry")}
          </Button>
        )
      }
    />
  );
}

export function Stars({ value, size = 14 }: { value: number; size?: number }) {
  return (
    <span className="inline-flex gap-0.5" aria-label={`${value}/5`}>
      {[1, 2, 3, 4, 5].map((i) => (
        <Star
          key={i}
          style={{ width: size, height: size }}
          className={
            i <= Math.round(value) ? "fill-warning text-warning" : "text-line fill-surface-2"
          }
        />
      ))}
    </span>
  );
}

export function Toggle({
  checked,
  onChange,
  disabled,
  label,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
  label: string;
}) {
  return (
    <button
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => {
        haptic.select();
        onChange(!checked);
      }}
      className={clsx(
        "relative h-7 w-12 shrink-0 rounded-full transition disabled:opacity-50",
        checked ? "bg-success" : "bg-surface-2 ring-1 ring-line",
      )}
    >
      <motion.span
        layout
        transition={{ type: "spring", stiffness: 600, damping: 35 }}
        className={clsx(
          "absolute top-1 size-5 rounded-full bg-white shadow",
          checked ? "right-1" : "left-1",
        )}
      />
    </button>
  );
}

export function Progress({
  value,
  tone = "accent",
}: {
  value: number;
  tone?: "accent" | "warning";
}) {
  return (
    <div className="h-1.5 overflow-hidden rounded-full bg-surface-2">
      <motion.div
        initial={{ width: 0 }}
        animate={{ width: `${Math.min(100, Math.max(0, value * 100))}%` }}
        transition={{ duration: 0.7, ease: "easeOut" }}
        className={clsx("h-full rounded-full", tone === "accent" ? "bg-accent" : "bg-warning")}
      />
    </div>
  );
}

export function Sheet({
  open,
  onClose,
  title,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title?: string;
  children: ReactNode;
}) {
  return (
    <AnimatePresence>
      {open && (
        <>
          <motion.div
            className="fixed inset-0 z-40 bg-black/40 backdrop-blur-[2px]"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
          />
          <motion.div
            role="dialog"
            aria-modal="true"
            className="fixed inset-x-0 bottom-0 z-50 mx-auto max-h-[85vh] max-w-xl overflow-y-auto rounded-t-3xl bg-surface px-5 pt-3 pb-safe shadow-2xl"
            initial={{ y: "100%" }}
            animate={{ y: 0 }}
            exit={{ y: "100%" }}
            transition={{ type: "spring", stiffness: 420, damping: 40 }}
          >
            <div className="mx-auto mb-4 h-1 w-10 rounded-full bg-line" />
            {title && <h3 className="mb-4 text-lg font-bold">{title}</h3>}
            {children}
          </motion.div>
        </>
      )}
    </AnimatePresence>
  );
}

export function Row({
  label,
  value,
  strong,
}: {
  label: ReactNode;
  value: ReactNode;
  strong?: boolean;
}) {
  return (
    <div className="flex items-center justify-between gap-3 py-1.5 text-[15px]">
      <span className="text-muted">{label}</span>
      <span className={clsx("text-right", strong ? "text-lg font-bold" : "font-medium")}>
        {value}
      </span>
    </div>
  );
}

/** One row of a grouped settings-style list. */
export function ListItem({
  icon: Icon,
  label,
  hint,
  value,
  onClick,
  tone = "accent",
}: {
  icon: LucideIcon;
  label: string;
  hint?: string;
  value?: ReactNode;
  onClick?: () => void;
  tone?: "accent" | "success" | "warning" | "danger";
}) {
  const tones = {
    accent: "bg-accent-soft text-accent",
    success: "bg-success/12 text-success",
    warning: "bg-warning/14 text-warning",
    danger: "bg-danger/12 text-danger",
  };
  return (
    <button
      onClick={() => {
        haptic.tap();
        onClick?.();
      }}
      className="flex w-full items-center gap-3 px-4 py-3 text-left transition active:bg-surface-2"
    >
      <span className={clsx("grid size-9 shrink-0 place-items-center rounded-xl", tones[tone])}>
        <Icon className="size-[18px]" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate font-medium">{label}</span>
        {hint && <span className="block truncate text-xs text-muted">{hint}</span>}
      </span>
      {value !== undefined && <span className="text-sm text-muted">{value}</span>}
    </button>
  );
}
