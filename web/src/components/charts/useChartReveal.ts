import { useCallback, useEffect, useRef, useState } from "react";
import { MOTION } from "../../theme/customTokens";

export interface ChartRevealState {
  containerRef: React.RefObject<HTMLDivElement>;
  /** Eased animation progress in [0, 1] using cubicOut. */
  progress: number;
  /** Linear time progress in [0, 1]. */
  rawProgress: number;
  /** Elapsed milliseconds within the current animation cycle. */
  elapsedMs: number;
  /** Increments every time the animation replays (useful for CSS key resets). */
  replayKey: number;
  /** Whether user prefers reduced motion. */
  reducedMotion: boolean;
  /** Replay the entrance animation from 0 -> 1. */
  replay: () => void;
}

/**
 * Shared reveal hook mirroring lieflat-chart's obsReveal pattern:
 * - Waits until scrolled into view via IntersectionObserver (threshold 0.12).
 * - Runs a single requestAnimationFrame tween tracking linear rawProgress + elapsedMs
 *   and eased cubicOut progress for choreographed multi-stage SVG motion.
 * - Automatically replays whenever triggerKey changes after first entry.
 * - Immediately settles at 1 when prefers-reduced-motion is enabled.
 * - Supports click-to-replay via replay().
 */
export function useChartReveal(
  durationMs: number = MOTION.ENTER_MS,
  triggerKey?: string | number,
): ChartRevealState {
  const containerRef = useRef<HTMLDivElement>(null);
  const rafRef = useRef<number | null>(null);
  const hasEnteredRef = useRef(false);
  const prevTriggerRef = useRef(triggerKey);

  const [reducedMotion, setReducedMotion] = useState<boolean>(() => {
    if (typeof window === "undefined" || !window.matchMedia) return false;
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  });

  const [rawProgress, setRawProgress] = useState<number>(() => (reducedMotion ? 1 : 0));
  const [replayKey, setReplayKey] = useState<number>(0);

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = (e: MediaQueryListEvent) => {
      setReducedMotion(e.matches);
      if (e.matches) {
        if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
        setRawProgress(1);
      }
    };
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  const startTween = useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (reducedMotion) {
      setRawProgress(1);
      return;
    }
    setRawProgress(0);
    const start = performance.now();
    const safeDuration = Math.max(120, durationMs);
    const tick = (now: number) => {
      const elapsed = now - start;
      const raw = Math.min(1, elapsed / safeDuration);
      setRawProgress(raw);
      if (raw < 1) {
        rafRef.current = requestAnimationFrame(tick);
      } else {
        rafRef.current = null;
      }
    };
    rafRef.current = requestAnimationFrame(tick);
  }, [durationMs, reducedMotion]);

  const replay = useCallback(() => {
    setReplayKey((k) => k + 1);
    startTween();
  }, [startTween]);

  // Initial scroll-into-view trigger
  useEffect(() => {
    if (reducedMotion) {
      hasEnteredRef.current = true;
      setRawProgress(1);
      return;
    }
    if (hasEnteredRef.current) {
      return;
    }
    const node = containerRef.current;
    if (!node) {
      hasEnteredRef.current = true;
      startTween();
      return;
    }
    if (typeof IntersectionObserver === "undefined") {
      hasEnteredRef.current = true;
      startTween();
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting && !hasEnteredRef.current) {
          hasEnteredRef.current = true;
          startTween();
          io.disconnect();
        }
      },
      { threshold: 0.12 },
    );
    io.observe(node);
    return () => {
      io.disconnect();
    };
  }, [reducedMotion, startTween]);

  // Cancel active RAF on unmount
  useEffect(() => {
    return () => {
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = null;
      }
    };
  }, []);

  // Automatically replay when triggerKey changes after first entry
  useEffect(() => {
    if (prevTriggerRef.current !== triggerKey) {
      prevTriggerRef.current = triggerKey;
      if (hasEnteredRef.current) {
        replay();
      }
    }
  }, [triggerKey, replay]);

  const effectiveRaw = reducedMotion ? 1 : rawProgress;
  const elapsedMs = effectiveRaw * durationMs;
  const progress = reducedMotion ? 1 : MOTION.cubicOut(effectiveRaw);

  return {
    containerRef,
    progress,
    rawProgress: effectiveRaw,
    elapsedMs,
    replayKey,
    reducedMotion,
    replay,
  };
}
