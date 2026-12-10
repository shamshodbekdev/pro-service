import clsx from "clsx";
import { useState } from "react";

import { brandLogoUrl, FULL_BLEED } from "@/lib/brands";

const SIZES = {
  sm: "size-10 rounded-xl",
  md: "size-12 rounded-[14px]",
  lg: "size-[72px] rounded-[20px]",
};

export function BrandLogo({
  service,
  name,
  imageUrl,
  size = "md",
}: {
  service: string;
  name: string;
  imageUrl?: string | null;
  size?: keyof typeof SIZES;
}) {
  const [failed, setFailed] = useState(false);
  const src = imageUrl ?? brandLogoUrl(service);
  return (
    <div
      className={clsx(
        "grid shrink-0 place-items-center overflow-hidden bg-white ring-1 ring-black/5 dark:ring-white/10",
        SIZES[size],
      )}
    >
      {src && !failed ? (
        <img
          src={src}
          alt={name}
          loading="lazy"
          onError={() => setFailed(true)}
          className={clsx("object-contain", FULL_BLEED.has(service) ? "size-[78%]" : "size-[62%]")}
        />
      ) : (
        <span className="text-lg font-bold text-slate-700">{name.slice(0, 1).toUpperCase()}</span>
      )}
    </div>
  );
}
