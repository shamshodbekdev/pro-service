import clsx from "clsx";
import type { LucideIcon } from "lucide-react";
import type { InputHTMLAttributes, ReactNode, TextareaHTMLAttributes } from "react";
import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui";

import type { AdminOrder, I18n } from "./api";

export function AdminHeader({
  title,
  subtitle,
  action,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <header className="mb-5 flex items-start justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-2xl leading-tight font-extrabold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
      </div>
      {action}
    </header>
  );
}

export function Stat({
  icon: Icon,
  label,
  value,
  hint,
  tone = "accent",
}: {
  icon: LucideIcon;
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: "accent" | "success" | "warning" | "danger";
}) {
  const tones = {
    accent: "bg-accent-soft text-accent",
    success: "bg-success/12 text-success",
    warning: "bg-warning/14 text-warning",
    danger: "bg-danger/12 text-danger",
  };
  return (
    <div className="rounded-card border border-line bg-surface p-3.5 shadow-card">
      <div className="flex items-center gap-2">
        <span className={clsx("grid size-8 place-items-center rounded-lg", tones[tone])}>
          <Icon className="size-4" />
        </span>
        <span className="truncate text-xs font-medium text-muted">{label}</span>
      </div>
      <p className="mt-2 truncate text-lg font-extrabold tabular-nums">{value}</p>
      {hint && <p className="truncate text-xs text-muted">{hint}</p>}
    </div>
  );
}

const ORDER_TONES: Record<
  AdminOrder["status"],
  "neutral" | "success" | "warning" | "danger" | "accent"
> = {
  awaiting_payment: "neutral",
  pending_review: "warning",
  paid: "accent",
  delivering: "accent",
  delivered: "success",
  rejected: "danger",
  expired: "neutral",
  cancelled: "neutral",
  needs_attention: "danger",
  refunded: "neutral",
};

export function OrderStatusBadge({ status }: { status: AdminOrder["status"] }) {
  const { t } = useTranslation();
  return <Badge tone={ORDER_TONES[status]}>{t(`admin.order_status.${status}`)}</Badge>;
}

const inputClass =
  "w-full rounded-xl border border-line bg-surface px-3 text-[15px] outline-none placeholder:text-muted focus:border-accent";

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-sm font-semibold">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-muted">{hint}</span>}
    </label>
  );
}

export function TextInput(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={clsx(inputClass, "h-11", props.className)} />;
}

export function TextArea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...props} className={clsx(inputClass, "resize-y py-2.5", props.className)} />;
}

export function Select({
  value,
  onChange,
  options,
}: {
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
}) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className={clsx(inputClass, "h-11")}
    >
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

const LANGS = ["uz", "ru", "en"] as const;

/** Three inputs (uz/ru/en) for a translated text. */
export function I18nFields({
  label,
  value,
  onChange,
  multiline,
}: {
  label: string;
  value: I18n;
  onChange: (v: I18n) => void;
  multiline?: boolean;
}) {
  return (
    <fieldset className="space-y-2">
      <legend className="mb-1.5 text-sm font-semibold">{label}</legend>
      {LANGS.map((lang) => (
        <div key={lang} className="flex items-start gap-2">
          <span className="mt-3 w-7 shrink-0 text-xs font-bold text-muted uppercase">{lang}</span>
          {multiline ? (
            <TextArea
              rows={3}
              value={value[lang] ?? ""}
              onChange={(e) => onChange({ ...value, [lang]: e.target.value })}
            />
          ) : (
            <TextInput
              value={value[lang] ?? ""}
              onChange={(e) => onChange({ ...value, [lang]: e.target.value })}
            />
          )}
        </div>
      ))}
    </fieldset>
  );
}

/** Money input in so'm (the API stores tiyin). */
export function MoneyInput({
  value,
  onChange,
}: {
  value: number | null;
  onChange: (tiyin: number | null) => void;
}) {
  return (
    <TextInput
      inputMode="numeric"
      value={value === null ? "" : String(Math.round(value / 100))}
      onChange={(e) => {
        const digits = e.target.value.replace(/\D/g, "");
        onChange(digits ? Number(digits) * 100 : null);
      }}
    />
  );
}

export function Segmented<T extends string>({
  value,
  onChange,
  options,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string; count?: number }[];
}) {
  return (
    <div className="no-scrollbar -mx-4 mb-4 flex gap-2 overflow-x-auto px-4">
      {options.map((o) => (
        <button
          key={o.value}
          onClick={() => onChange(o.value)}
          className={clsx(
            "inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full border px-3.5 text-sm font-medium whitespace-nowrap transition",
            o.value === value
              ? "border-transparent bg-accent text-white"
              : "border-line bg-surface text-muted",
          )}
        >
          {o.label}
          {o.count !== undefined && o.count > 0 && (
            <span
              className={clsx(
                "rounded-full px-1.5 text-xs",
                o.value === value ? "bg-white/25" : "bg-accent-soft text-accent",
              )}
            >
              {o.count}
            </span>
          )}
        </button>
      ))}
    </div>
  );
}

export function Pager({
  page,
  pages,
  onPage,
}: {
  page: number;
  pages: number;
  onPage: (p: number) => void;
}) {
  const { t } = useTranslation();
  if (pages <= 1) return null;
  return (
    <div className="mt-4 flex items-center justify-between text-sm">
      <button
        disabled={page <= 1}
        onClick={() => onPage(page - 1)}
        className="rounded-lg px-3 py-2 font-semibold text-accent disabled:opacity-40"
      >
        {t("admin.prev")}
      </button>
      <span className="text-muted">
        {page} / {pages}
      </span>
      <button
        disabled={page >= pages}
        onClick={() => onPage(page + 1)}
        className="rounded-lg px-3 py-2 font-semibold text-accent disabled:opacity-40"
      >
        {t("admin.next")}
      </button>
    </div>
  );
}
