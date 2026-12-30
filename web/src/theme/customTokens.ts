/**
 * High-contrast Bento design tokens aligned with FRONTEND_SPEC.md v1.0.
 *
 * Surface hierarchy: Pure white canvas (#FFFFFF) + flat borderless Bento cards (#F5F5F7).
 * Contrast rule: ALWAYS pair #000000 ink on #C2FF47 fill.
 * NEVER render #C2FF47 text on a light/white surface.
 */

export const CUSTOM = {
  // Surfaces
  CANVAS: "#FFFFFF",
  BENTO: "#F5F5F7",
  BENTO_ALT: "#EAE9EE",
  CARD: "#FFFFFF",
  CARD_DARK: "#18181B",
  SURFACE_ALT: "#EFEFF2",

  // Ink & Neutrals
  INK: "#000000",
  INK_SUB: "#3A3A3C",
  INK_DARK: "#18181B",
  MUTED: "#6E6E73",
  MICRO_LABEL: "#71717A",
  HAIRLINE: "#E2E1E6",
  BORDER: "#E5E4E8",
  GRID: "#E2E1E6",
  FAINT: "#A1A1AA",
  PULSE_MUTED: "#CBCAD0",

  // Hero Accent (Acid Lime <= 8% area, ALWAYS paired with #000000 ink)
  HERO: "#C2FF47",
  HERO_INK: "#000000",
  HERO_DARK_TEXT: "#3F6212",
  HERO_SOFT_BG: "#F2FCE2",
  HERO_SOFT_END: "#DEF9A4",
  INSIGHT_MUTED: "#5B6354",
  INSIGHT_BAR_MUTED: "#B7C4A2",
  INSIGHT_GRID: "#8E9E75",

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
    "radial-gradient(circle at 50% 42%, #FAFDF4 0%, #F2F9E4 52%, #DEF9A4 100%)",
  CARD_SHADOW: "0 4px 20px rgba(0,0,0,0.03)",
  TOOLTIP_SHADOW: "0 10px 28px rgba(0,0,0,0.10)",
} as const;

export const MOTION = {
  HERO_CURVE_MS: 500, // User-locked 0.5s pen-stroke curve from Day 1 to tau
  HERO_TOTAL_MS: 880, // 3-stage Hero choreography total duration
  ENTER_MS: 900,
  ENTER_SLOW_MS: 1150,
  STAGGER_DAY_MS: 15,
  STAGGER_STEM_MS: 18,
  STAGGER_BAR_MS: 100,
  STAGGER_ROW_MS: 60,
  STAGGER_RUNG_MS: 120,
  cubicOut: (t: number): number => {
    const c = Math.max(0, Math.min(1, t));
    return 1 - Math.pow(1 - c, 3);
  },
  quarticOut: (t: number): number => {
    const c = Math.max(0, Math.min(1, t));
    return 1 - Math.pow(1 - c, 4);
  },
  easeStroke: (t: number): number => {
    const c = Math.max(0, Math.min(1, t));
    return c < 0.5 ? 2 * c * c : 1 - Math.pow(-2 * c + 2, 2) / 2;
  },
} as const;

export const SHAPE = {
  CARD_RADIUS: 24,
  TOOLTIP_RADIUS: 12,
  BAR_RADIUS: 9999,
} as const;

export type CustomTokens = typeof CUSTOM;
