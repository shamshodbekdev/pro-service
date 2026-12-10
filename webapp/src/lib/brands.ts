import {
  Clapperboard,
  GraduationCap,
  LayoutGrid,
  Palette,
  Popcorn,
  ShieldCheck,
  Sparkles,
  type LucideIcon,
} from "lucide-react";

/** Real brand logos stored in public/brands (see public/brands/SOURCES.md). */
const LOGOS: Record<string, string> = {
  adobe: "adobe.svg",
  autodesk: "autodesk.svg",
  canva: "canva.png",
  capcut: "capcut.svg",
  chatgpt: "chatgpt.png",
  claude: "claude.svg",
  duolingo: "duolingo.svg",
  expressvpn: "expressvpn.svg",
  figma: "figma.svg",
  gemini: "gemini.svg",
  icloud: "icloud.svg",
  midjourney: "midjourney.svg",
  perplexity: "perplexity.svg",
  prime: "prime.svg",
};

// Full-bleed app icons fill the tile; glyph logos sit on white with padding.
export const FULL_BLEED = new Set(["canva", "adobe", "prime"]);

export function brandLogoUrl(service: string): string | null {
  const file = LOGOS[service];
  return file ? `/brands/${file}` : null;
}

const CATEGORY_ICONS: Record<string, LucideIcon> = {
  design: Palette,
  video: Clapperboard,
  movies: Popcorn,
  ai: Sparkles,
  education: GraduationCap,
  security: ShieldCheck,
};

export function categoryIcon(slug: string): LucideIcon {
  return CATEGORY_ICONS[slug] ?? LayoutGrid;
}
