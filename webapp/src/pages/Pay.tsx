import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { motion } from "framer-motion";
import { useTranslation } from "react-i18next";

import { Check, CircleCheck, FlaskConical } from "lucide-react";
import { Button, Card, ErrorState, Row, Skeleton } from "@/components/ui";
import { keys, useConfig } from "@/hooks/queries";
import { useApiError } from "@/hooks/useApiError";
import { useFormat } from "@/hooks/useFormat";
import { api } from "@/lib/api";
import { haptic } from "@/lib/telegram";

/** Demo checkout. It calls the same idempotent payment handler a real provider webhook will. */
export function PayPage({ externalId }: { externalId: string }) {
  const { t } = useTranslation();
  const f = useFormat();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const onError = useApiError();
  const config = useConfig();
  const data = useQuery({
    queryKey: ["demo-payment", externalId],
    queryFn: () => api.demoPayment(externalId),
  });

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["demo-payment", externalId] });
    void qc.invalidateQueries({ queryKey: ["orders"] });
    void qc.invalidateQueries({ queryKey: keys.subscriptions });
  };
  const confirmPay = useMutation({
    mutationFn: () => api.demoConfirm(externalId),
    onSuccess: (order) => {
      haptic.success();
      qc.setQueryData(keys.order(String(order.id)), order);
      refresh();
    },
    onError,
  });
  const cancel = useMutation({
    mutationFn: () => api.demoCancel(externalId),
    onSuccess: (order) => {
      refresh();
      void navigate({
        to: "/order/$orderId",
        params: { orderId: String(order.id) },
        replace: true,
      });
    },
    onError,
  });

  if (data.isError) return <ErrorState error={data.error} onRetry={() => void data.refetch()} />;
  if (data.isPending) return <Skeleton className="h-96" />;
  const { payment, order } = data.data;
  const done = confirmPay.isSuccess || payment.status === "succeeded";
  const openOrder = () =>
    void navigate({ to: "/order/$orderId", params: { orderId: String(order.id) }, replace: true });

  if (done)
    return (
      <motion.div
        initial={{ opacity: 0, scale: 0.95 }}
        animate={{ opacity: 1, scale: 1 }}
        className="flex flex-col items-center pt-16 text-center"
      >
        <motion.div
          initial={{ scale: 0 }}
          animate={{ scale: 1 }}
          transition={{ type: "spring", stiffness: 300, damping: 15, delay: 0.1 }}
          className="grid size-24 place-items-center rounded-full bg-success text-5xl text-white shadow-2xl shadow-success/40"
        >
          <Check className="size-12" strokeWidth={3} />
        </motion.div>
        <h1 className="mt-6 text-2xl font-extrabold">
          {confirmPay.isSuccess ? t("pay.success") : t("pay.already_paid")}
        </h1>
        <p className="mt-2 max-w-xs text-muted">{t("pay.success_hint")}</p>
        <p className="mt-4 text-3xl font-extrabold">{f.money(payment.amount)}</p>
        <Button className="mt-8" size="lg" onClick={openOrder}>
          {t("pay.open_order")}
        </Button>
      </motion.div>
    );

  const closed = payment.status !== "pending" || order.status !== "pending";
  return (
    <div className="space-y-4">
      {payment.test_mode && (
        <div className="rounded-2xl border border-warning/30 bg-warning/10 px-4 py-3 text-sm font-medium text-warning">
          <FlaskConical className="mr-1.5 inline size-4 align-[-3px]" />
          <b>{t("common.test_mode")}</b> — {t("pay.test_banner")}
        </div>
      )}
      <div className="rounded-[28px] border border-line bg-gradient-to-br from-surface to-surface-2 p-6 text-center">
        <p className="text-sm text-muted">{t("pay.amount")}</p>
        <p className="mt-1 text-4xl font-extrabold tracking-tight">{f.money(payment.amount)}</p>
        <p
          className={`mt-3 text-2xl font-black ${payment.method === "payme" ? "text-[#33cccc]" : "text-[#0099ff]"}`}
        >
          {payment.method === "payme" ? "Payme" : "Click"}
        </p>
      </div>
      <Card>
        <Row label={t("pay.merchant")} value={config.data?.brand ?? "Pro Service"} />
        <Row label={t("pay.order")} value={order.public_id} />
        <Row label={order.product_name} value={f.duration(order.product.duration_days)} />
      </Card>
      {payment.test_mode && (
        <div className="relative h-44 overflow-hidden rounded-[24px] bg-gradient-to-br from-[#2a2a3d] to-[#14141d] p-5 font-mono text-white shadow-xl">
          <p className="text-xs tracking-widest text-white/50 uppercase">{t("pay.card")}</p>
          <p className="mt-8 text-xl tracking-[0.2em]">8600 •••• •••• 0000</p>
          <div className="mt-4 flex justify-between text-sm text-white/70">
            <span>TEST USER</span>
            <span>12/99</span>
          </div>
        </div>
      )}
      {closed ? (
        <Card className="text-center text-muted">
          <p>{t(`order.status.${order.status}`)}</p>
          <Button className="mt-3" variant="secondary" onClick={openOrder}>
            {t("pay.open_order")}
          </Button>
        </Card>
      ) : (
        <>
          <Button
            variant="success"
            size="lg"
            block
            icon={CircleCheck}
            loading={confirmPay.isPending}
            onClick={() => confirmPay.mutate()}
          >
            {t("pay.confirm")}
          </Button>
          <Button variant="ghost" block loading={cancel.isPending} onClick={() => cancel.mutate()}>
            {t("pay.cancel")}
          </Button>
        </>
      )}
    </div>
  );
}
