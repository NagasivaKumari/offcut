"use client";

import Icon from "@/components/ui/Icon";
import { useScrapImage } from "@/lib/hooks";
import type { ScrapRecord } from "@/lib/storage/scrapTypes";

export default function ScrapImage({ scrap, size = "md" }: { scrap: ScrapRecord; size?: "sm" | "md" | "lg" }) {
  const url = useScrapImage(scrap.id, scrap.image?.updated_at);
  return (
    <div className={`scrap-img scrap-img--${size}`}>
      {url ? (
        // eslint-disable-next-line @next/next/no-img-element -- local blob URL, not optimisable
        <img src={url} alt={`Photo of ${scrap.name}`} data-testid="scrap-photo" />
      ) : (
        <span className="scrap-img__none" role="img" aria-label={scrap.image ? "Loading photo" : "No photo"}>
          <Icon name="image" size={size === "sm" ? 16 : 24} />
        </span>
      )}
    </div>
  );
}
