/** Admin API client (`/api/v1/admin/*`). Amounts are in tiyin, like the user API. */

import { request, requestBlob } from "@/lib/api";
import type { Page } from "@/lib/types";

export type I18n = Partial<Record<"uz" | "ru" | "en", string>>;
export type AdminRole = "super_admin" | "admin" | "support";

export interface UserBrief {
  id: number;
  name: string;
  username: string | null;
  phone: string | null;
  language: string;
  is_banned: boolean;
  bot_blocked: boolean;
  points: number;
  registered_at: string | null;
  created_at: string;
}

export type AdminOrderStatus =
  | "awaiting_payment"
  | "pending_review"
  | "paid"
  | "delivering"
  | "delivered"
  | "rejected"
  | "expired"
  | "cancelled"
  | "needs_attention"
  | "refunded";
export type DeliveryType = "stock" | "bitrefill" | "manual";

export interface AdminOrder {
  id: number;
  public_id: string;
  status: AdminOrderStatus;
  user: UserBrief;
  product_id: number;
  product_name: I18n;
  service: string;
  price: number;
  discount: number;
  total: number;
  payment_method: string | null;
  auto_renew: boolean;
  is_renewal: boolean;
  admin_note: string | null;
  created_at: string;
  paid_at: string | null;
  delivered_at: string | null;
  cancelled_at: string | null;
  refunded_at: string | null;
  expires_at: string;
  delivery_type: DeliveryType;
  attention_reason: string | null;
  reject_reason: string | null;
  reviewed_by: number | null;
  reviewed_at: string | null;
  card_last4: string | null;
}

export interface AdminReceipt {
  id: number;
  order_id: number;
  status: "pending" | "approved" | "rejected" | "superseded";
  kind: "photo" | "document";
  file_name: string | null;
  mime_type: string | null;
  has_file: boolean;
  reviewed_by: number | null;
  reviewed_at: string | null;
  reject_reason: string | null;
  created_at: string;
}

export interface PaymentQueueItem {
  receipt: AdminReceipt;
  order: AdminOrder;
}

export interface PurchaseInfo {
  status: "creating" | "pending" | "complete" | "failed" | "uncertain";
  product_id: string;
  package_id: string | null;
  value: string | null;
  invoice_id: string | null;
  invoice_status: string | null;
  attempts: number;
  last_error: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface ReviewDecision {
  handled: boolean;
  reviewer_id: number | null;
  reviewer_name: string | null;
  order: AdminOrder;
}

export interface PaymentCard {
  id: number;
  masked: string;
  last4: string;
  holder_name: string;
  card_type: "humo" | "uzcard" | "visa" | "mastercard" | "other";
  bank: string;
  is_primary: boolean;
  is_active: boolean;
  last_used_at: string | null;
  label: string;
  auto_enabled: boolean;
}

export interface CardInput {
  number: string;
  holder_name: string;
  card_type: PaymentCard["card_type"];
  bank: string;
  is_primary: boolean;
  is_active: boolean;
  label?: string;
  auto_enabled?: boolean;
}

export interface Balance {
  amount: string;
  currency: string;
  low: boolean;
}

export interface BitrefillStatus {
  source: "db" | "env" | "none";
  masked: string | null;
  updated_at: string | null;
  updated_by: number | null;
  balance: Balance | null;
}

export interface BitrefillProduct {
  id: string;
  name: string;
  country_code: string;
  country_name: string;
  currency: string;
  image: string | null;
  in_stock: boolean;
  packages: { id: string; value: string; price: string | null }[];
  range: { min: string; max: string; step: string; price_rate: string | null } | null;
}

export interface Counters {
  pending_review: number;
  needs_attention: number;
  manual_delivery: number;
  open_tickets: number;
  unprofitable?: number;
}

export interface AdminOrderDetail extends AdminOrder {
  payments: {
    id: number;
    provider: string;
    method: string;
    status: string;
    amount: number;
    external_id: string;
    created_at: string;
    completed_at: string | null;
  }[];
  receipts: AdminReceipt[];
  purchase: PurchaseInfo | null;
}

export interface Dashboard {
  users_total: number;
  users_registered: number;
  users_today: number;
  users_week: number;
  revenue_today: number;
  revenue_week: number;
  revenue_month: number;
  orders_today: number;
  orders_week: number;
  orders_month: number;
  pending_orders: number;
  manual_delivery: number;
  pending_review: number;
  needs_attention: number;
  delivering: number;
  open_tickets: number;
  pending_reviews: number;
  days: { day: string; orders: number; revenue: number }[];
  top_products: {
    product_id: number;
    name: I18n;
    service: string;
    orders: number;
    revenue: number;
  }[];
  low_stock: {
    product_id: number;
    name: I18n;
    service: string;
    stock: number;
    threshold: number;
  }[];
  bitrefill_balance: Balance | null;
}

export interface AdminProduct {
  id: number;
  slug: string;
  category_id: number;
  service: string;
  name: I18n;
  short_description: I18n;
  description: I18n;
  emoji: string;
  custom_emoji_id: string | null;
  duration_days: number;
  price: number;
  old_price: number | null;
  is_active: boolean;
  is_popular: boolean;
  auto_renew_available: boolean;
  position: number;
  sold_count: number;
  stock: number;
  low_stock_threshold: number;
  delivery_type: DeliveryType;
  bitrefill_product_id: string | null;
  bitrefill_package_id: string | null;
  bitrefill_value: string | null;
  bitrefill_name: string | null;
  bitrefill_cost: string | null;
  bitrefill_currency: string | null;
}

export type ProductPatch = Partial<
  Omit<AdminProduct, "id" | "slug" | "sold_count" | "stock"> & { clear_old_price: boolean }
>;

export interface AdminCategory {
  id: number;
  slug: string;
  name: I18n;
  emoji: string;
  custom_emoji_id: string | null;
  position: number;
  is_active: boolean;
  product_count: number;
}

export interface UserDetail extends UserBrief {
  full_name: string | null;
  role: AdminRole | null;
  orders: number;
  spent: number;
  active_subscriptions: number;
  recent_orders: AdminOrder[];
}

export interface Promo {
  id: number;
  code: string;
  kind: "percent" | "fixed";
  value: number;
  max_uses: number | null;
  per_user_limit: number;
  used_count: number;
  min_order: number;
  expires_at: string | null;
  is_active: boolean;
  product_ids: number[];
  created_at: string;
}

export type PromoInput = Omit<Promo, "id" | "used_count" | "created_at">;

export interface AdminBanner {
  id: number;
  title: I18n;
  subtitle: I18n;
  gradient: string;
  product_id: number | null;
  link: string | null;
  position: number;
  is_active: boolean;
}

export type BannerInput = Omit<AdminBanner, "id">;

export interface AdminReview {
  id: number;
  order_id: number;
  rating: number;
  text: string | null;
  status: "pending" | "approved" | "rejected";
  user: UserBrief;
  product_name: I18n;
  service: string;
  created_at: string;
}

export interface AdminTicket {
  id: number;
  status: "open" | "answered" | "closed";
  subject: string;
  user: UserBrief;
  last_message_at: string;
  created_at: string;
}

export interface AdminTicketMessage {
  id: number;
  sender: "user" | "admin";
  text: string | null;
  has_media: boolean;
  created_at: string;
}

export type Audience = "all" | "language" | "buyers" | "non_buyers";

export interface Broadcast {
  id: number;
  text: string;
  audience: Audience;
  language: string | null;
  status: "draft" | "scheduled" | "running" | "done" | "cancelled" | "failed";
  total: number;
  sent: number;
  blocked: number;
  failed: number;
  buttons: { text: string; url: string }[];
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface BroadcastInput {
  text: string;
  audience: Audience;
  language: string | null;
  buttons: { text: string; url: string }[];
}

export interface EmojiEntry {
  key: string;
  fallback: string;
  custom_emoji_id: string | null;
  description: string;
}

export interface RuntimeSettings {
  brand_name: string;
  welcome_text: I18n;
  support_text: I18n;
  support_username: string;
  reviews_channel_url: string;
  post_reviews_to_channel: boolean;
  order_expiry_minutes: number;
  referral_points_registration: number;
  referral_points_purchase: number;
  custom_emoji_enabled: boolean;
  low_stock_alerts: boolean;
  maintenance_mode: boolean;
  receipt_reminder_minutes: number;
  card_strategy: "primary" | "round_robin" | "least_loaded";
  payment_instructions: I18n;
  bitrefill_low_balance: number;
  bitrefill_sync_minutes: number;
  cost_tolerance_percent: number;
  unavailable_hidden: boolean;
  fx_mode: "auto" | "manual";
  fx_manual_rates: Record<string, number>;
  fx_buffer_percent: number;
  fx_refresh_hours: number;
  default_markup_percent: number;
  price_rounding: number;
  price_ending: number;
  min_profit_uzs: number;
  min_profit_percent: number;
}

export type PriceMode = "markup" | "manual";

export interface Quote {
  mode: PriceMode;
  cost: string | null;
  cost_currency: string | null;
  rate: string | null;
  cost_tiyin: number | null;
  markup: number;
  markup_source: "product" | "category" | "default";
  price: number;
  min_price: number | null;
  profit: number | null;
  profit_percent: number | null;
  unprofitable: boolean;
  problem: "no_cost" | "no_rate" | null;
}

export interface PricingRow {
  id: number;
  name: I18n;
  service: string;
  category_id: number;
  category: I18n;
  delivery_type: "stock" | "bitrefill" | "manual";
  is_active: boolean;
  product_markup: number | null;
  old_price: number | null;
  available: boolean;
  provider_error: string | null;
  synced_at: string | null;
  price_updated_at: string | null;
  unprofitable_since: string | null;
  bitrefill_name: string | null;
  quote: Quote;
}

export interface Rates {
  source: "auto" | "manual";
  buffer_percent: number;
  rates: Record<string, string>;
  manual_rates: Record<string, number>;
  rate_date: string | null;
  updated_at: string | null;
  refresh_hours: number;
}

export interface Pricing {
  rows: PricingRow[];
  rates: Rates;
  categories: { id: number; name: I18n; markup_percent: number | null }[];
  default_markup: number;
  last_sync: string | null;
  sync_running: boolean;
}

export interface PriceInput {
  mode?: PriceMode | null;
  markup_percent?: number | null;
  clear_markup?: boolean;
  price?: number | null;
  old_price?: number | null;
  clear_old_price?: boolean;
  cost?: string | null;
  cost_currency?: "USD" | "UZS" | null;
  clear_cost?: boolean;
}

export interface PriceHistory {
  id: number;
  reason: string;
  admin_id: number | null;
  cost: string | null;
  cost_currency: string | null;
  rate: string | null;
  cost_tiyin: number | null;
  old_price: number | null;
  price: number;
  mode: string;
  markup_percent: number | null;
  created_at: string;
}

export interface AdminEntry {
  user_id: number;
  role: AdminRole;
  name: string | null;
  username: string | null;
}

export interface AuditEntry {
  id: number;
  admin_id: number;
  action: string;
  entity: string;
  entity_id: string | null;
  data: Record<string, unknown>;
  created_at: string;
}

const A = "/v1/admin";

export const adminApi = {
  dashboard: () => request<Dashboard>("GET", `${A}/dashboard`),

  orders: (query: { status?: string; q?: string; user_id?: number; page?: number }) =>
    request<Page<AdminOrder>>("GET", `${A}/orders`, { query }),
  order: (id: number) => request<AdminOrderDetail>("GET", `${A}/orders/${id}`),
  cancelOrder: (id: number) => request<AdminOrder>("POST", `${A}/orders/${id}/cancel`),
  refundOrder: (id: number, note: string | null) =>
    request<AdminOrder>("POST", `${A}/orders/${id}/refund`, { body: { note } }),
  deliverOrder: (id: number, credentials: string) =>
    request<AdminOrder>("POST", `${A}/orders/${id}/deliver`, { body: { credentials } }),
  noteOrder: (id: number, note: string) =>
    request<AdminOrder>("PUT", `${A}/orders/${id}/note`, { body: { note } }),

  products: () => request<AdminProduct[]>("GET", `${A}/products`),
  product: (id: number) => request<AdminProduct>("GET", `${A}/products/${id}`),
  updateProduct: (id: number, body: ProductPatch) =>
    request<AdminProduct>("PATCH", `${A}/products/${id}`, { body }),
  createProduct: (body: ProductPatch & { slug: string }) =>
    request<AdminProduct>("POST", `${A}/products`, { body }),
  addStock: (id: number, lines: string[]) =>
    request<{ added: number; duplicates: number; stock: number }>(
      "POST",
      `${A}/products/${id}/stock`,
      { body: { lines } },
    ),
  categories: () => request<AdminCategory[]>("GET", `${A}/categories`),
  updateCategory: (id: number, body: Partial<AdminCategory>) =>
    request<AdminCategory>("PATCH", `${A}/categories/${id}`, { body }),

  users: (query: { q?: string; banned?: boolean; page?: number }) =>
    request<Page<UserBrief>>("GET", `${A}/users`, { query }),
  user: (id: number) => request<UserDetail>("GET", `${A}/users/${id}`),
  banUser: (id: number, banned: boolean) =>
    request<UserDetail>("POST", `${A}/users/${id}/ban`, { body: { banned } }),
  adjustPoints: (id: number, delta: number, note: string) =>
    request<UserDetail>("POST", `${A}/users/${id}/points`, { body: { delta, note } }),
  admins: () => request<AdminEntry[]>("GET", `${A}/admins`),
  setAdmin: (user_id: number, role: "admin" | "support" | null) =>
    request<AdminEntry[]>("PUT", `${A}/admins`, { body: { user_id, role } }),

  promos: () => request<Promo[]>("GET", `${A}/promos`),
  savePromo: (body: PromoInput, id?: number) =>
    id
      ? request<Promo>("PUT", `${A}/promos/${id}`, { body })
      : request<Promo>("POST", `${A}/promos`, { body }),
  banners: () => request<AdminBanner[]>("GET", `${A}/banners`),
  saveBanner: (body: BannerInput, id?: number) =>
    id
      ? request<AdminBanner>("PUT", `${A}/banners/${id}`, { body })
      : request<AdminBanner>("POST", `${A}/banners`, { body }),
  deleteBanner: (id: number) => request<undefined>("DELETE", `${A}/banners/${id}`),

  reviews: (query: { status?: string; page?: number }) =>
    request<Page<AdminReview>>("GET", `${A}/reviews`, { query }),
  moderate: (id: number, approve: boolean) =>
    request<AdminReview>("POST", `${A}/reviews/${id}/moderate`, { body: { approve } }),
  tickets: (query: { status?: string; page?: number }) =>
    request<Page<AdminTicket>>("GET", `${A}/tickets`, { query }),
  ticketMessages: (id: number) =>
    request<AdminTicketMessage[]>("GET", `${A}/tickets/${id}/messages`),
  reply: (id: number, text: string) =>
    request<{ delivered: boolean; messages: AdminTicketMessage[] }>(
      "POST",
      `${A}/tickets/${id}/reply`,
      {
        body: { text },
      },
    ),
  closeTicket: (id: number) => request<AdminTicket>("POST", `${A}/tickets/${id}/close`),

  broadcasts: () => request<Broadcast[]>("GET", `${A}/broadcasts`),
  audience: (audience: Audience, language: string | null) =>
    request<{ total: number }>("GET", `${A}/broadcasts/audience`, {
      query: { audience, language },
    }),
  createBroadcast: (body: BroadcastInput) =>
    request<Broadcast>("POST", `${A}/broadcasts`, { body }),
  cancelBroadcast: (id: number) => request<Broadcast>("POST", `${A}/broadcasts/${id}/cancel`),

  counters: () => request<Counters>("GET", `${A}/counters`),
  receiptFile: (id: number) => requestBlob(`${A}/receipts/${id}/file`),
  payments: (query: { status?: string; q?: string; page?: number }) =>
    request<Page<PaymentQueueItem>>("GET", `${A}/payments`, { query }),
  approve: (orderId: number) => request<ReviewDecision>("POST", `${A}/orders/${orderId}/approve`),
  reject: (orderId: number, reason: string) =>
    request<ReviewDecision>("POST", `${A}/orders/${orderId}/reject`, { body: { reason } }),
  retryDelivery: (orderId: number, force = false) =>
    request<AdminOrder>("POST", `${A}/orders/${orderId}/retry`, { body: { force } }),

  cards: () => request<PaymentCard[]>("GET", `${A}/cards`),
  cardNumber: (id: number) => request<{ number: string }>("GET", `${A}/cards/${id}/number`),
  saveCard: (body: CardInput, id?: number) =>
    id
      ? request<PaymentCard>("PUT", `${A}/cards/${id}`, { body })
      : request<PaymentCard>("POST", `${A}/cards`, { body }),
  deleteCard: (id: number) => request<undefined>("DELETE", `${A}/cards/${id}`),

  bitrefill: () => request<BitrefillStatus>("GET", `${A}/bitrefill`),
  setBitrefillKey: (key: string) =>
    request<BitrefillStatus>("PUT", `${A}/bitrefill/key`, { body: { key } }),
  removeBitrefillKey: () => request<BitrefillStatus>("DELETE", `${A}/bitrefill/key`),
  testBitrefill: () =>
    request<{ ok: boolean; error: string | null; balance: Balance | null }>(
      "POST",
      `${A}/bitrefill/test`,
    ),
  bitrefillSearch: (q: string, country?: string) =>
    request<BitrefillProduct[]>("GET", `${A}/bitrefill/products`, { query: { q, country } }),
  bitrefillProduct: (id: string) =>
    request<BitrefillProduct>("GET", `${A}/bitrefill/products/${encodeURIComponent(id)}`),

  pricing: () => request<Pricing>("GET", `${A}/pricing`),
  previewPrice: (id: number, body: PriceInput) =>
    request<Quote>("POST", `${A}/pricing/${id}/preview`, { body }),
  savePrice: (id: number, body: PriceInput) =>
    request<Quote>("PUT", `${A}/pricing/${id}`, { body }),
  bulkPrice: (
    body: PriceInput & {
      scope: "selected" | "category" | "all";
      product_ids?: number[];
      category_id?: number | null;
    },
  ) => request<{ applied: number; blocked: number[] }>("POST", `${A}/pricing/bulk`, { body }),
  categoryMarkup: (id: number, markup_percent: number | null) =>
    request<{ applied: number; blocked: number[] }>("PUT", `${A}/pricing/categories/${id}`, {
      body: { markup_percent },
    }),
  priceHistory: (id: number) => request<PriceHistory[]>("GET", `${A}/pricing/${id}/history`),
  refreshRates: () => request<Rates>("POST", `${A}/pricing/rates/refresh`),
  syncNow: () => request<{ started: boolean; running: boolean }>("POST", `${A}/pricing/sync`),
  settings: () => request<RuntimeSettings>("GET", `${A}/settings`),
  updateSettings: (body: Partial<RuntimeSettings>) =>
    request<RuntimeSettings>("PATCH", `${A}/settings`, { body }),
  emoji: () => request<EmojiEntry[]>("GET", `${A}/emoji`),
  updateEmoji: (key: string, body: { custom_emoji_id: string | null; fallback?: string }) =>
    request<EmojiEntry>("PATCH", `${A}/emoji/${encodeURIComponent(key)}`, { body }),
  audit: (page: number) => request<Page<AuditEntry>>("GET", `${A}/audit`, { query: { page } }),
};

export const adminKeys = {
  all: ["admin"] as const,
  dashboard: ["admin", "dashboard"] as const,
  orders: (q: object) => ["admin", "orders", q] as const,
  order: (id: number) => ["admin", "order", id] as const,
  products: ["admin", "products"] as const,
  product: (id: number) => ["admin", "product", id] as const,
  categories: ["admin", "categories"] as const,
  users: (q: object) => ["admin", "users", q] as const,
  user: (id: number) => ["admin", "user", id] as const,
  admins: ["admin", "admins"] as const,
  promos: ["admin", "promos"] as const,
  banners: ["admin", "banners"] as const,
  reviews: (q: object) => ["admin", "reviews", q] as const,
  tickets: (q: object) => ["admin", "tickets", q] as const,
  ticket: (id: number) => ["admin", "ticket", id] as const,
  broadcasts: ["admin", "broadcasts"] as const,
  settings: ["admin", "settings"] as const,
  pricing: ["admin", "pricing"] as const,
  priceHistory: (id: number) => ["admin", "price-history", id] as const,
  counters: ["admin", "counters"] as const,
  payments: (q: object) => ["admin", "payments", q] as const,
  cards: ["admin", "cards"] as const,
  bitrefill: ["admin", "bitrefill"] as const,
  emoji: ["admin", "emoji"] as const,
  audit: (page: number) => ["admin", "audit", page] as const,
};
