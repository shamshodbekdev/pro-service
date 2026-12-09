import { createRootRoute, createRoute, createRouter } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { RequireRegistered } from "@/components/Gate";
import { Layout } from "@/components/Layout";
import { Empty } from "@/components/ui";
import { CategoryPage, SearchPage } from "@/pages/Catalog";
import { HomePage } from "@/pages/Home";
import { OrderPage } from "@/pages/Order";
import { OrdersPage } from "@/pages/Orders";
import { PayPage } from "@/pages/Pay";
import { ProductPage } from "@/pages/Product";
import { ProfilePage } from "@/pages/Profile";
import { ReferralPage } from "@/pages/Referral";
import { ReviewsPage } from "@/pages/Reviews";
import { SubscriptionsPage } from "@/pages/Subscriptions";
import { SupportPage } from "@/pages/Support";

function NotFound() {
  const { t } = useTranslation();
  return <Empty icon="🧭" title={t("errors.not_found")} />;
}

const rootRoute = createRootRoute({ component: Layout, notFoundComponent: NotFound });

const route = <P extends string>(path: P, component: () => React.JSX.Element) =>
  createRoute({ getParentRoute: () => rootRoute, path, component });

const registered = (Page: () => React.JSX.Element) => () => (
  <RequireRegistered>
    <Page />
  </RequireRegistered>
);

const homeRoute = route("/", HomePage);
const searchRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/search",
  validateSearch: (s: Record<string, unknown>): { q?: string } =>
    typeof s.q === "string" ? { q: s.q } : {},
  component: function Search() {
    const { q } = searchRoute.useSearch();
    return <SearchPage initial={q} />;
  },
});
const categoryRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/category/$categoryId",
  component: function Category() {
    const { categoryId } = categoryRoute.useParams();
    return <CategoryPage key={categoryId} categoryId={Number(categoryId)} />;
  },
});
const productRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/product/$productId",
  component: function Product() {
    const { productId } = productRoute.useParams();
    return <ProductPage key={productId} productId={Number(productId)} />;
  },
});
const orderRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/order/$orderId",
  component: registered(function Order() {
    const { orderId } = orderRoute.useParams();
    return <OrderPage key={orderId} orderRef={orderId} />;
  }),
});
const payRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/pay/$externalId",
  component: registered(function Pay() {
    const { externalId } = payRoute.useParams();
    return <PayPage externalId={externalId} />;
  }),
});
const ordersRoute = route("/orders", registered(OrdersPage));
const subscriptionsRoute = route("/subscriptions", registered(SubscriptionsPage));
const profileRoute = route("/profile", registered(ProfilePage));
const referralRoute = route("/referral", registered(ReferralPage));
const reviewsRoute = route("/reviews", ReviewsPage);
const supportRoute = route("/support", registered(SupportPage));

export const routeTree = rootRoute.addChildren([
  homeRoute,
  searchRoute,
  categoryRoute,
  productRoute,
  orderRoute,
  payRoute,
  ordersRoute,
  subscriptionsRoute,
  profileRoute,
  referralRoute,
  reviewsRoute,
  supportRoute,
]);

export const router = createRouter({
  routeTree,
  defaultPreload: "intent",
  scrollRestoration: true,
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
