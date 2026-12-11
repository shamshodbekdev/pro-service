import {
  createRootRoute,
  createRoute,
  createRouter,
  lazyRouteComponent,
  redirect,
  type RouteComponent,
} from "@tanstack/react-router";
import { Compass } from "lucide-react";
import { useTranslation } from "react-i18next";

import type { StatusSearch } from "@/admin/pages/Inbox";
import type { OrdersSearch } from "@/admin/pages/Orders";
import type { PaymentsSearch } from "@/admin/pages/Payments";
import type { UsersSearch } from "@/admin/pages/Users";
import { RequireRegistered } from "@/components/Gate";
import { Layout } from "@/components/Layout";
import { Empty } from "@/components/ui";
import { CatalogPage, type CatalogSearch } from "@/pages/Catalog";
import { HomePage } from "@/pages/Home";
import { OrderPage } from "@/pages/Order";
import { OrdersPage } from "@/pages/Orders";
import { ProductPage } from "@/pages/Product";
import { ProfilePage } from "@/pages/Profile";
import { ReferralPage } from "@/pages/Referral";
import { ReviewsPage } from "@/pages/Reviews";
import { SubscriptionsPage } from "@/pages/Subscriptions";
import { SupportPage } from "@/pages/Support";

function NotFound() {
  const { t } = useTranslation();
  return <Empty icon={Compass} title={t("errors.not_found")} />;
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

const catalogRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/catalog",
  validateSearch: (s: Record<string, unknown>): CatalogSearch => ({
    category: typeof s.category === "number" && s.category > 0 ? s.category : undefined,
    q: typeof s.q === "string" && s.q ? s.q.slice(0, 64) : undefined,
    focus: s.focus === true ? true : undefined,
  }),
  component: function Catalog() {
    return <CatalogPage search={catalogRoute.useSearch()} />;
  },
});

// Old links (bot buttons, bookmarks) keep working.
const categoryRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/category/$categoryId",
  beforeLoad: ({ params }) => {
    // eslint-disable-next-line @typescript-eslint/only-throw-error -- TanStack Router redirect idiom
    throw redirect({
      to: "/catalog",
      search: { category: Number(params.categoryId) || undefined },
      replace: true,
    });
  },
});
const searchRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/search",
  beforeLoad: ({ search }) => {
    const q = (search as Record<string, unknown>).q;
    // eslint-disable-next-line @typescript-eslint/only-throw-error -- TanStack Router redirect idiom
    throw redirect({
      to: "/catalog",
      search: { q: typeof q === "string" ? q : undefined, focus: true },
      replace: true,
    });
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
const ordersRoute = route("/orders", registered(OrdersPage));
const subscriptionsRoute = route("/subscriptions", registered(SubscriptionsPage));
const profileRoute = route("/profile", registered(ProfilePage));
const referralRoute = route("/referral", registered(ReferralPage));
const reviewsRoute = route("/reviews", ReviewsPage);
const supportRoute = route("/support", registered(SupportPage));

// ----------------------------------------------------------------- admin
// The admin panel is its own chunk: customers never download it.

const AdminLayout = lazyRouteComponent(() => import("@/admin/AdminLayout"), "AdminLayout");
const orders = () => import("@/admin/pages/Orders");
const products = () => import("@/admin/pages/Products");
const users = () => import("@/admin/pages/Users");
const inbox = () => import("@/admin/pages/Inbox");
const marketing = () => import("@/admin/pages/Marketing");
const system = () => import("@/admin/pages/System");
const payments = () => import("@/admin/pages/Payments");
const PricingPage = lazyRouteComponent(() => import("@/admin/pages/Pricing"), "PricingPage");
const DashboardPage = lazyRouteComponent(() => import("@/admin/pages/Dashboard"), "DashboardPage");
const BroadcastPage = lazyRouteComponent(() => import("@/admin/pages/Broadcast"), "BroadcastPage");
const AdminOrdersPage = lazyRouteComponent(orders, "OrdersPage");
const OrderDetailPage = lazyRouteComponent(orders, "OrderDetailPage");
const ProductsPage = lazyRouteComponent(products, "ProductsPage");
const ProductEditPage = lazyRouteComponent(products, "ProductEditPage");
const UsersPage = lazyRouteComponent(users, "UsersPage");
const UserDetailPage = lazyRouteComponent(users, "UserDetailPage");
const ReviewsAdminPage = lazyRouteComponent(inbox, "ReviewsAdminPage");
const TicketsPage = lazyRouteComponent(inbox, "TicketsPage");
const TicketChatPage = lazyRouteComponent(inbox, "TicketChatPage");
const PromosPage = lazyRouteComponent(marketing, "PromosPage");
const BannersPage = lazyRouteComponent(marketing, "BannersPage");
const SettingsPage = lazyRouteComponent(system, "SettingsPage");
const PaymentsPage = lazyRouteComponent(payments, "PaymentsPage");
const AdminsPage = lazyRouteComponent(system, "AdminsPage");
const AuditPage = lazyRouteComponent(system, "AuditPage");

const str = (v: unknown) => (typeof v === "string" && v ? v.slice(0, 64) : undefined);
const num = (v: unknown) => (typeof v === "number" && v > 0 ? Math.floor(v) : undefined);

const adminRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/admin",
  component: AdminLayout,
});
const adminChild = <P extends string>(path: P, component: RouteComponent) =>
  createRoute({ getParentRoute: () => adminRoute, path, component });

const adminDashboard = adminChild("/", DashboardPage);
const adminOrders = createRoute({
  getParentRoute: () => adminRoute,
  path: "/orders",
  validateSearch: (s: Record<string, unknown>): OrdersSearch => ({
    status: str(s.status),
    q: typeof s.q === "number" ? String(s.q) : str(s.q),
    page: num(s.page),
  }),
  component: function AdminOrders() {
    return <AdminOrdersPage search={adminOrders.useSearch()} />;
  },
});
const adminOrder = createRoute({
  getParentRoute: () => adminRoute,
  path: "/orders/$orderId",
  component: function AdminOrder() {
    const { orderId } = adminOrder.useParams();
    return <OrderDetailPage key={orderId} orderId={Number(orderId)} />;
  },
});
const adminPayments = createRoute({
  getParentRoute: () => adminRoute,
  path: "/payments",
  validateSearch: (s: Record<string, unknown>): PaymentsSearch => ({
    status: str(s.status),
    q: str(s.q),
    page: num(s.page),
  }),
  component: function AdminPayments() {
    return <PaymentsPage search={adminPayments.useSearch()} />;
  },
});
const adminProducts = adminChild("/products", ProductsPage);
const adminProductNew = adminChild("/products/new", () => <ProductEditPage productId={null} />);
const adminProduct = createRoute({
  getParentRoute: () => adminRoute,
  path: "/products/$productId",
  component: function AdminProduct() {
    const { productId } = adminProduct.useParams();
    return <ProductEditPage key={productId} productId={Number(productId)} />;
  },
});
const adminUsers = createRoute({
  getParentRoute: () => adminRoute,
  path: "/users",
  validateSearch: (s: Record<string, unknown>): UsersSearch => ({
    q: typeof s.q === "number" ? String(s.q) : str(s.q),
    banned: s.banned === true ? true : undefined,
    page: num(s.page),
  }),
  component: function AdminUsers() {
    return <UsersPage search={adminUsers.useSearch()} />;
  },
});
const adminUser = createRoute({
  getParentRoute: () => adminRoute,
  path: "/users/$userId",
  component: function AdminUser() {
    const { userId } = adminUser.useParams();
    return <UserDetailPage key={userId} userId={Number(userId)} />;
  },
});
const statusSearch = (s: Record<string, unknown>): StatusSearch => ({
  status: str(s.status),
  page: num(s.page),
});
const adminReviews = createRoute({
  getParentRoute: () => adminRoute,
  path: "/reviews",
  validateSearch: statusSearch,
  component: function AdminReviews() {
    return <ReviewsAdminPage search={adminReviews.useSearch()} />;
  },
});
const adminTickets = createRoute({
  getParentRoute: () => adminRoute,
  path: "/tickets",
  validateSearch: statusSearch,
  component: function AdminTickets() {
    return <TicketsPage search={adminTickets.useSearch()} />;
  },
});
const adminTicket = createRoute({
  getParentRoute: () => adminRoute,
  path: "/tickets/$ticketId",
  component: function AdminTicket() {
    const { ticketId } = adminTicket.useParams();
    return <TicketChatPage key={ticketId} ticketId={Number(ticketId)} />;
  },
});

const adminTree = adminRoute.addChildren([
  adminDashboard,
  adminPayments,
  adminOrders,
  adminOrder,
  adminProducts,
  adminProductNew,
  adminProduct,
  adminUsers,
  adminUser,
  adminReviews,
  adminTickets,
  adminTicket,
  adminChild("/pricing", PricingPage),
  adminChild("/promos", PromosPage),
  adminChild("/banners", BannersPage),
  adminChild("/broadcast", BroadcastPage),
  adminChild("/settings", SettingsPage),
  adminChild("/admins", AdminsPage),
  adminChild("/audit", AuditPage),
]);

export const routeTree = rootRoute.addChildren([
  adminTree,
  homeRoute,
  catalogRoute,
  categoryRoute,
  searchRoute,
  productRoute,
  orderRoute,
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
