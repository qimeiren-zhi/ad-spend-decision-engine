/**
 * Pure presentation formatting helpers ONLY.
 *
 * SSOT Red Line: ZERO business metric calculations (no ROI, fee ratio,
 * spend gap, bridge factor, or probability math) anywhere in this file.
 */

import type { FeeRatioValue } from "../types/snapshot";

export const EMPTY_DISPLAY = "—";
export const INF_DISPLAY = "∞";

/** Format a FeeRatioValue (number | "INF" | null) verbatim as a percentage string. */
export function formatFeeRatio(
  value: FeeRatioValue | null | undefined,
  decimals = 2,
): string {
  if (value === null || value === undefined) return EMPTY_DISPLAY;
  if (value === "INF") return INF_DISPLAY;
  if (!Number.isFinite(value)) return EMPTY_DISPLAY;
  return `${(value * 100).toFixed(decimals)}%`;
}

/** Format a dimensionless ratio in [0, +inf) verbatim as a percentage string. */
export function formatPct(
  value: number | null | undefined,
  decimals = 1,
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return EMPTY_DISPLAY;
  }
  return `${(value * 100).toFixed(decimals)}%`;
}

/** Format a monetary amount using Intl.NumberFormat with the provided currency code. */
export function formatCurrency(
  value: number | null | undefined,
  currency = "USD",
  maximumFractionDigits = 0,
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return EMPTY_DISPLAY;
  }
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: currency.toUpperCase(),
      minimumFractionDigits: maximumFractionDigits,
      maximumFractionDigits,
    }).format(value);
  } catch {
    return `${currency.toUpperCase()} ${value.toLocaleString("en-US", {
      minimumFractionDigits: maximumFractionDigits,
      maximumFractionDigits,
    })}`;
  }
}

/** Format a plain scalar number verbatim with fixed decimals. */
export function formatNumber(
  value: number | null | undefined,
  decimals = 2,
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return EMPTY_DISPLAY;
  }
  return value.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

/** Format a small scientific number (e.g. residual centering check). */
export function formatScientific(
  value: number | null | undefined,
  digits = 2,
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return EMPTY_DISPLAY;
  }
  if (Math.abs(value) === 0) return "0";
  if (Math.abs(value) < 1e-4) return value.toExponential(digits);
  return value.toFixed(Math.max(digits, 4));
}

/** Format a compact spend/currency label suitable for chart axes. */
export function formatCompactCurrency(
  value: number | null | undefined,
  currency = "USD",
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return EMPTY_DISPLAY;
  }
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: currency.toUpperCase(),
      notation: "compact",
      maximumFractionDigits: 1,
    }).format(value);
  } catch {
    return value.toLocaleString("en-US", { maximumFractionDigits: 0 });
  }
}
