import clsx from "clsx";
import { AnimatePresence, motion } from "framer-motion";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { ApiError } from "@/lib/api";
import { haptic } from "@/lib/telegram";

type Variant = "primary" | "secondary" | "ghost" | "danger" | "success";

const variants: Record<Variant, string> = {
  primary: "gradient-accent text-white shadow-lg shadow-accent/25",
  secondary: "bg-surface-2 text-text border border-line",
  ghost: "bg-transparent text-muted",
  danger: "bg-danger/12 text-danger border border-danger/25",
  success: "bg-success text-white shadow-lg shadow-success/25",
};

export function Button({
  variant = "primary",
  loading = false,
  block = false,
  size = "md",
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
        "relative inline-flex items-center justify-center gap-2 rounded-2xl font-semibold transition active:scale-[0.98] disabled:opacity-50 disabled:active:scale-100",
        size === "sm" && "h-9 px-3 text-sm",
        size === "md" && "h-11 px-4 text-[15px]",
        size === "lg" && "h-13 px-5 text-base",
        block && "w-full",
        variants[variant],
        className,
      )}
    >
      {loading ? <Spinner className="size-5" /> : children}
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
        "block w-full rounded-card border border-line bg-surface p-4 text-left",
        onClick && "transition active:scale-[0.99] active:bg-surface-2",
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
  onClick,
}: {
  active?: boolean;
  children: ReactNode;
  onClick?: () => void;
}) {
  return (
    <button
      onClick={() => {
        haptic.select();
        onClick?.();
      }}
      className={clsx(
        "h-9 shrink-0 rounded-full border px-4 text-sm font-medium whitespace-nowrap transition",
        active ? "border-transparent bg-text text-bg" : "border-line bg-surface text-muted",
      )}
    >
      {children}
    </button>
  );
}

export function Badge({
  tone = "neutral",
  children,
  className,
}: {
  tone?: "neutral" | "success" | "warning" | "danger" | "accent";
  children: ReactNode;
  className?: string;
}) {
  const tones = {
    neutral: "bg-white/8 text-muted",
    success: "bg-success/15 text-success",
    warning: "bg-warning/15 text-warning",
    danger: "bg-danger/15 text-danger",
    accent: "bg-accent/18 text-[#b9a8ff]",
  };
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold",
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return (
    <div className={clsx("relative overflow-hidden rounded-xl bg-surface-2", className)}>
      <div className="absolute inset-0 -translate-x-full animate-[shimmer_1.4s_infinite] bg-gradient-to-r from-transparent via-white/5 to-transparent" />
    </div>
  );
}

export function ListSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-3">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-20" />
      ))}
    </div>
  );
}

export function SectionTitle({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-3 flex items-center justify-between">
      <h2 className="text-lg font-bold tracking-tight">{children}</h2>
      {action}
    </div>
  );
}

export function Empty({
  icon = "✨",
  title,
  hint,
  action,
}: {
  icon?: string;
  title: string;
  hint?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center px-6 py-14 text-center">
      <div className="mb-4 grid size-16 place-items-center rounded-3xl bg-surface-2 text-3xl">
        {icon}
      </div>
      <p className="text-base font-semibold">{title}</p>
      {hint && <p className="mt-1 text-sm text-muted">{hint}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const { t } = useTranslation();
  const message =
    error instanceof ApiError
      ? error.code === "network"
        ? t("common.network")
        : error.message || t("common.error")
      : t("common.error");
  return (
    <Empty
      icon="⚠️"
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

export function Stars({ value, size = "sm" }: { value: number; size?: "sm" | "lg" }) {
  return (
    <span
      className={clsx("inline-flex tracking-tight", size === "lg" ? "text-2xl" : "text-sm")}
      aria-label={`${value}/5`}
    >
      {[1, 2, 3, 4, 5].map((i) => (
        <span key={i} className={i <= Math.round(value) ? "text-warning" : "text-white/15"}>
          ★
        </span>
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
        checked ? "bg-success" : "bg-white/15",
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
    <div className="h-2 overflow-hidden rounded-full bg-white/8">
      <motion.div
        initial={{ width: 0 }}
        animate={{ width: `${Math.min(100, Math.max(0, value * 100))}%` }}
        transition={{ duration: 0.8, ease: "easeOut" }}
        className={clsx(
          "h-full rounded-full",
          tone === "accent" ? "gradient-accent" : "bg-warning",
        )}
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
            className="fixed inset-0 z-40 bg-black/60 backdrop-blur-sm"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
          />
          <motion.div
            role="dialog"
            aria-modal="true"
            className="fixed inset-x-0 bottom-0 z-50 max-h-[85vh] overflow-y-auto rounded-t-[28px] border-t border-line bg-surface px-5 pt-3 pb-safe"
            initial={{ y: "100%" }}
            animate={{ y: 0 }}
            exit={{ y: "100%" }}
            transition={{ type: "spring", stiffness: 420, damping: 40 }}
          >
            <div className="mx-auto mb-4 h-1 w-10 rounded-full bg-white/15" />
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
  label: string;
  value: ReactNode;
  strong?: boolean;
}) {
  return (
    <div className="flex items-center justify-between py-1.5 text-[15px]">
      <span className="text-muted">{label}</span>
      <span className={clsx(strong ? "text-lg font-bold" : "font-medium")}>{value}</span>
    </div>
  );
}
