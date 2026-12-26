/**
 * Ledgerix-inspired high-contrast design tokens for Fee-Ratio Decision Engine.
 *
 * Single locked palette — DO NOT use lieflat-chart paper-gray (#F0EFEB)
 * or built-in presets (porcelain / palm / wire).
 *
 * Contrast rule: ALWAYS pair #000000 ink on #C2FF47 fill.
 * NEVER render #C2FF47 text on a light/white surface.
 */

export const CUSTOM = {
  // Surfaces
  CANVAS: "#F5F5F7",
  CARD: "#FFFFFF",
  CARD_DARK: "#0B0B0D",
  SURFACE_ALT: "#EFEFF2",

  // Ink & Neutrals
  INK: "#000000",
  INK_SUB: "#3A3A3C",
  MUTED: "#6E6E73",
  MICRO_LABEL: "#71717A",
  HAIRLINE: "#EAE9EC",
  BORDER: "#E5E5EA",
  GRID: "#E5E5EA",
  FAINT: "#A1A1AA",

  // Hero Accent (Acid Lime)
  HERO: "#C2FF47",
  HERO_INK: "#000000",
  HERO_DARK_TEXT: "#3F6212",
  HERO_SOFT_BG: "#F4FCE6",
  HERO_SOFT_END: "#E2FAAD",

  // Semantic Status Tokens (WCAG >= 4.5:1 text contrast on tinted surface)
  OK_BG: "#F2FCE2",
  OK_BORDER: "#BEF264",
  OK_INK: "#365314",

  CAUTION_BG: "#FFFBEB",
  CAUTION_BORDER: "#F59E0B",
  CAUTION_INK: "#92400E",

  ALERT_BG: "#FEF2F2",
  ALERT_BORDER: "#EF4444",
  ALERT_INK: "#991B1B",

  // Gradients & Shadows
  INSIGHT_GRADIENT:
    "radial-gradient(ellipse at top right, rgba(194,255,71,0.22), transparent 62%), linear-gradient(145deg, #FFFFFF 45%, #F4FCE6 100%)",
  DARK_GLOW:
    "radial-gradient(ellipse at top right, rgba(194,255,71,0.18), transparent 60%)",
  CARD_SHADOW: "0 4px 20px rgba(0,0,0,0.03)",
  TOOLTIP_SHADOW: "0 10px 28px rgba(0,0,0,0.10)",
} as const;

export const MOTION = {
  ENTER_MS: 850,
  ENTER_SLOW_MS: 1100,
  STAGGER_STEM_MS: 22,
  STAGGER_RUNG_MS: 90,
  quarticOut: (t: number): number => 1 - Math.pow(1 - t, 4),
} as const;

export const SHAPE = {
  CARD_RADIUS: 24,
  TOOLTIP_RADIUS: 12,
  BAR_RADIUS: 9999,
} as const;

export type CustomTokens = typeof CUSTOM;
