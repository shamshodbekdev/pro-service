export type Lang = "uz" | "ru" | "en";
export type OrderStatus =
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
export type PaymentMethod = "card" | "payme" | "click";
export type PaymentStatus = "pending" | "succeeded" | "failed" | "cancelled" | "refunded";

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  per_page: number;
  pages: number;
}

export interface Config {
  brand: string;
  bot_username: string;
  languages: Lang[];
  default_language: Lang;
  payment_instructions: string;
  receipt_max_bytes: number;
  order_expiry_minutes: number;
  reviews_channel_url: string;
  support_username: string;
}

export interface Me {
  id: number;
  first_name: string;
  full_name: string | null;
  username: string | null;
  phone: string | null;
  language: Lang;
  language_selected: boolean;
  registered: boolean;
  registered_at: string | null;
  points: number;
  role: "super_admin" | "admin" | "support" | null;
}

export interface Category {
  id: number;
  slug: string;
  name: string;
  emoji: string;
  product_count: number;
}

export interface ProductBrief {
  id: number;
  slug: string;
  service: string;
  service_name: string;
  name: string;
  emoji: string;
  duration_days: number;
  image_url: string | null;
}

export interface Product extends ProductBrief {
  category_id: number;
  short_description: string;
  description: string;
  price: number;
  old_price: number | null;
  discount_percent: number;
  stock: number;
  in_stock: boolean;
  /** Bitrefill or manual delivery: always available, no stock count. */
  on_demand: boolean;
  sold_count: number;
  rating: number | null;
  reviews_count: number;
  tags: string[];
  is_popular: boolean;
  auto_renew_available: boolean;
}

export interface Banner {
  id: number;
  title: string;
  subtitle: string;
  gradient: string;
  image_url: string | null;
  product_id: number | null;
  link: string | null;
}

export interface Payment {
  id: number;
  external_id: string;
  method: PaymentMethod;
  provider: string;
  status: PaymentStatus;
  amount: number;
}

export interface PayCard {
  /** Digits only; formatted in groups of four for display. */
  number: string;
  holder_name: string;
  card_type: string;
  bank: string;
}

export interface ReceiptBrief {
  id: number;
  status: "pending" | "approved" | "rejected" | "superseded";
  kind: "photo" | "document";
  created_at: string;
  reject_reason: string | null;
}

export interface Order {
  id: number;
  public_id: string;
  status: OrderStatus;
  product: ProductBrief;
  product_name: string;
  price: number;
  discount: number;
  total: number;
  promo_code: string | null;
  payment_method: PaymentMethod | null;
  auto_renew: boolean;
  is_renewal: boolean;
  expires_at: string;
  created_at: string;
  paid_at: string | null;
  delivered_at: string | null;
  can_review: boolean;
  payment: Payment | null;
  card: PayCard | null;
  reject_reason: string | null;
  receipt: ReceiptBrief | null;
}

export interface Credentials {
  order_id: number;
  public_id: string;
  credentials: string;
  valid_until: string | null;
}

export interface PromoQuote {
  code: string;
  price: number;
  discount: number;
  total: number;
}

export interface Profile {
  me: Me;
  purchases: number;
  spent: number;
  active_subscriptions: number;
  invited: number;
}

export interface Subscription {
  id: number;
  order_id: number;
  product: ProductBrief;
  price: number;
  starts_at: string;
  expires_at: string;
  days_left: number;
  progress: number;
  auto_renew: boolean;
  auto_renew_available: boolean;
}

export interface Referral {
  link: string;
  points_total: number;
  my_points: number;
  my_place: number | null;
  invited: number;
  points_registration: number;
  points_purchase: number;
  contest: {
    id: number;
    title: string;
    description: string;
    starts_at: string;
    ends_at: string;
    prizes: { place: number; title: string }[];
  } | null;
  leaderboard: { place: number; name: string; points: number; is_me: boolean }[];
}

export interface Review {
  id: number;
  rating: number;
  text: string | null;
  author: string;
  product_name: string;
  service: string;
  created_at: string;
}

export interface ServiceRating {
  service: string;
  name: string;
  rating: number | null;
  count: number;
  product_count: number;
}

export interface Ticket {
  id: number;
  status: "open" | "answered" | "closed";
  subject: string;
  last_message_at: string;
  created_at: string;
}

export interface TicketMessage {
  id: number;
  sender: "user" | "admin";
  text: string | null;
  has_media: boolean;
  created_at: string;
}
