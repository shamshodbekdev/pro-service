import { initData } from "./telegram";
import type {
  Banner,
  Category,
  Config,
  Credentials,
  Me,
  Order,
  Page,
  Payment,
  PaymentMethod,
  Product,
  Profile,
  PromoQuote,
  Referral,
  Review,
  ServiceRating,
  Subscription,
  Ticket,
  TicketMessage,
} from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

let language = "uz";
export function setApiLanguage(lang: string): void {
  language = lang;
}

type Query = Record<string, string | number | boolean | undefined | null>;

export async function request<T>(
  method: "GET" | "POST" | "PATCH" | "PUT" | "DELETE",
  path: string,
  options: { body?: unknown; query?: Query; form?: FormData } = {},
): Promise<T> {
  const url = new URL(`/api${path}`, window.location.origin);
  for (const [key, value] of Object.entries(options.query ?? {})) {
    if (value !== undefined && value !== null && value !== "")
      url.searchParams.set(key, String(value));
  }
  const headers: Record<string, string> = {
    Authorization: `tma ${initData()}`,
    "Accept-Language": language,
  };
  let body: BodyInit | undefined;
  if (options.form) body = options.form;
  else if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }
  let response: Response;
  try {
    response = await fetch(url, { method, headers, body });
  } catch {
    throw new ApiError(0, "network", "");
  }
  if (response.status === 204) return undefined as T;
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error = (data as { error?: { code?: string; message?: string } } | null)?.error;
    throw new ApiError(response.status, error?.code ?? "unexpected", error?.message ?? "");
  }
  return data as T;
}

export const api = {
  config: () => request<Config>("GET", "/v1/config"),
  me: () => request<Me>("GET", "/v1/me"),
  setLanguage: (language: string) => request<Me>("PATCH", "/v1/me", { body: { language } }),
  profile: () => request<Profile>("GET", "/v1/profile"),

  categories: () => request<Category[]>("GET", "/v1/categories"),
  banners: () => request<Banner[]>("GET", "/v1/banners"),
  products: (query: Query) => request<Page<Product>>("GET", "/v1/products", { query }),
  product: (id: number) => request<Product>("GET", `/v1/products/${id}`),
  variants: (id: number) => request<Product[]>("GET", `/v1/products/${id}/variants`),
  productReviews: (id: number, page = 1) =>
    request<Page<Review>>("GET", `/v1/products/${id}/reviews`, { query: { page } }),
  reviewServices: () => request<ServiceRating[]>("GET", "/v1/reviews/services"),
  reviews: (service: string | undefined, page = 1) =>
    request<Page<Review>>("GET", "/v1/reviews", { query: { service, page } }),

  createOrder: (product_id: number, promo_code?: string, auto_renew = false) =>
    request<Order>("POST", "/v1/orders", { body: { product_id, promo_code, auto_renew } }),
  orders: (status: string, page = 1) =>
    request<Page<Order>>("GET", "/v1/orders", { query: { status, page } }),
  order: (ref: string | number) => request<Order>("GET", `/v1/orders/${ref}`),
  applyPromo: (id: number, code: string | null) =>
    request<Order>("POST", `/v1/orders/${id}/promo`, { body: { code } }),
  cancelOrder: (id: number) => request<Order>("POST", `/v1/orders/${id}/cancel`),
  pay: (id: number, method: PaymentMethod) =>
    request<Order>("POST", `/v1/orders/${id}/pay`, { body: { method } }),
  credentials: (id: number) => request<Credentials>("GET", `/v1/orders/${id}/credentials`),
  quotePromo: (product_id: number, code: string) =>
    request<PromoQuote>("POST", "/v1/promo/quote", { body: { product_id, code } }),

  demoPayment: (externalId: string) =>
    request<{ payment: Payment; order: Order }>("GET", `/v1/payments/demo/${externalId}`),
  demoConfirm: (externalId: string) =>
    request<Order>("POST", `/v1/payments/demo/${externalId}/confirm`),
  demoCancel: (externalId: string) =>
    request<Order>("POST", `/v1/payments/demo/${externalId}/cancel`),

  subscriptions: () => request<Subscription[]>("GET", "/v1/subscriptions"),
  setAutoRenew: (id: number, auto_renew: boolean) =>
    request<Subscription[]>("PATCH", `/v1/subscriptions/${id}`, { body: { auto_renew } }),
  renew: (id: number) => request<Order>("POST", `/v1/subscriptions/${id}/renew`),

  referral: () => request<Referral>("GET", "/v1/referral"),
  reviewable: () => request<Order[]>("GET", "/v1/reviews/reviewable"),
  createReview: (order_id: number, rating: number, text: string | null) =>
    request<Review>("POST", "/v1/reviews", { body: { order_id, rating, text } }),

  tickets: () => request<Ticket[]>("GET", "/v1/tickets"),
  ticketMessages: (id: number) => request<TicketMessage[]>("GET", `/v1/tickets/${id}/messages`),
  sendTicketMessage: (text: string) =>
    request<TicketMessage[]>("POST", "/v1/tickets/messages", { body: { text } }),
};
