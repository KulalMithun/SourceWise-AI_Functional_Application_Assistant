"use client";

import React, { useEffect, useRef, useState } from "react";

export function CountUpNumber({ value, durationMs = 260 }: { value: number; durationMs?: number }) {
  const [display, setDisplay] = useState(value);
  const animatedOnceRef = useRef(false);

  useEffect(() => {
    if (animatedOnceRef.current) {
      setDisplay(value);
      return;
    }
    animatedOnceRef.current = true;
    if (
      typeof window === "undefined" ||
      window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
      value === 0
    ) {
      setDisplay(value);
      return;
    }
    let frameId = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const progress = Math.min(1, (now - start) / durationMs);
      const eased = 1 - Math.pow(1 - progress, 3);
      setDisplay(Math.round(value * eased));
      if (progress < 1) {
        frameId = requestAnimationFrame(tick);
      } else {
        setDisplay(value);
      }
    };
    setDisplay(0);
    frameId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frameId);
  }, [value, durationMs]);

  return <span className="tabular-nums">{display}</span>;
}
