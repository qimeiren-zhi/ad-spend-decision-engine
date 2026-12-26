import { useCallback, useEffect, useRef, useState } from "react";
import { MOTION } from "../../theme/customTokens";

export interface ChartRevealState {
  containerRef: React.RefObject<HTMLDivElement>;
  /** Eased animation progress in [0, 1] using quarticOut. */
  progress: number;
  /** Increments every time the animation replays (useful for CSS key resets). */
  replayKey: number;
  /** Whether user prefers reduced motion. */
  reducedMotion: boolean;
  /** Replay the entrance animation from 0 → 1. */
  replay: () => void;
}

/**
 * Shared reveal hook mirroring lieflat-chart's obsReveal pattern:
 * - Waits until scrolled into view via IntersectionObserver (threshold 0.2).
 * - Runs a single requestAnimationFrame tween eased by quarticOut.
 * - Immediately settles at 1 when prefers-reduced-motion is enabled.
 * - Supports click-to-replay via replay().
 */
export function useChartReveal(durationMs: number = MOTION.ENTER_MS): ChartRevealState {
  const containerRef = useRef<HTMLDivElement>(null);
  const rafRef = useRef<number | null>(null);
  const hasEnteredRef = useRef(false);

  const [reducedMotion, setReducedMotion] = useState<boolean>(() => {
    if (typeof window === "undefined" || !window.matchMedia) return false;
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  });

  const [progress, setProgress] = useState<number>(() => (reducedMotion ? 1 : 0));
  const [replayKey, setReplayKey] = useState<number>(0);

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = (e: MediaQueryListEvent) => {
      setReducedMotion(e.matches);
      if (e.matches) {
        if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
        setProgress(1);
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
      setProgress(1);
      return;
    }
    setProgress(0);
    const start = performance.now();
    const tick = (now: number) => {
      const elapsed = now - start;
      const raw = Math.min(1, elapsed / Math.max(120, durationMs));
      setProgress(MOTION.quarticOut(raw));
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

  useEffect(() => {
    if (reducedMotion) {
      setProgress(1);
      return;
    }
    const node = containerRef.current;
    if (!node) {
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
      { threshold: 0.15 },
    );
    io.observe(node);
    return () => {
      io.disconnect();
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
    };
  }, [reducedMotion, startTween]);

  return { containerRef, progress, replayKey, reducedMotion, replay };
}
