import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";

export const keys = {
  config: ["config"] as const,
  me: ["me"] as const,
  profile: ["profile"] as const,
  categories: ["categories"] as const,
  banners: ["banners"] as const,
  products: (q: Record<string, unknown>) => ["products", q] as const,
  product: (id: number) => ["product", id] as const,
  variants: (id: number) => ["variants", id] as const,
  productReviews: (id: number) => ["product-reviews", id] as const,
  order: (ref: string | number) => ["order", String(ref)] as const,
  orders: (status: string) => ["orders", status] as const,
  subscriptions: ["subscriptions"] as const,
  referral: ["referral"] as const,
  reviewServices: ["review-services"] as const,
  reviews: (service: string | undefined) => ["reviews", service ?? "all"] as const,
  reviewable: ["reviewable"] as const,
  tickets: ["tickets"] as const,
  ticketMessages: (id: number) => ["ticket-messages", id] as const,
};

export function useConfig() {
  return useQuery({ queryKey: keys.config, queryFn: api.config, staleTime: 5 * 60_000 });
}

export function useMe() {
  return useQuery({ queryKey: keys.me, queryFn: api.me, staleTime: 60_000 });
}
