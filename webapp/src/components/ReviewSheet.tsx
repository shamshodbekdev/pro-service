import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Star } from "lucide-react";
import { keys } from "@/hooks/queries";
import { useApiError } from "@/hooks/useApiError";
import { api } from "@/lib/api";
import { haptic } from "@/lib/telegram";
import type { Order } from "@/lib/types";

import { useToast } from "./toast";
import { Button, Sheet } from "./ui";

export function ReviewSheet({
  order,
  onClose,
  onDone,
}: {
  order: Order | null;
  onClose: () => void;
  onDone?: () => void;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const onError = useApiError();
  const qc = useQueryClient();
  const [rating, setRating] = useState(5);
  const [text, setText] = useState("");
  const submit = useMutation({
    mutationFn: () => api.createReview(order?.id ?? 0, rating, text.trim() || null),
    onSuccess: () => {
      toast(t("reviews.thanks"), "success");
      setText("");
      void qc.invalidateQueries({ queryKey: keys.reviewable });
      onDone?.();
      onClose();
    },
    onError,
  });
  return (
    <Sheet open={order !== null} onClose={onClose} title={order?.product_name}>
      <div className="mb-4 flex justify-center gap-2">
        {[1, 2, 3, 4, 5].map((i) => (
          <button
            key={i}
            aria-label={`${i}`}
            onClick={() => {
              haptic.select();
              setRating(i);
            }}
            className="p-1 transition active:scale-90"
          >
            <Star
              className={`size-9 transition ${i <= rating ? "fill-warning text-warning" : "fill-surface-2 text-line"}`}
            />
          </button>
        ))}
      </div>
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        maxLength={1000}
        rows={4}
        placeholder={t("reviews.rating_placeholder")}
        className="w-full resize-none rounded-xl border border-line bg-surface-2 p-3 outline-none focus:border-accent"
      />
      <Button
        className="mt-4"
        size="lg"
        block
        loading={submit.isPending}
        onClick={() => submit.mutate()}
      >
        {t("reviews.submit")}
      </Button>
    </Sheet>
  );
}
