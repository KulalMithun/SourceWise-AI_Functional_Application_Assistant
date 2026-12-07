"use client";

import React, { useEffect, useId, useState } from "react";
import mermaid from "mermaid";
import { useTheme } from "@/lib/theme-context";

export function MermaidDiagram({ chart }: { chart: string }) {
  const { theme } = useTheme();
  const id = useId().replace(/:/g, "");
  const [svg, setSvg] = useState<string | null>(null);

  useEffect(() => {
    let mounted = true;
    mermaid.initialize({
      startOnLoad: false,
      theme: theme === "dark" ? "dark" : "neutral",
      securityLevel: "strict",
    });
    mermaid
      .render(`sw_mermaid_${id}`, chart)
      .then((res) => {
        if (mounted) setSvg(res.svg);
      })
      .catch(() => {
        if (mounted) setSvg(null);
      });
    return () => {
      mounted = false;
    };
  }, [chart, id, theme]);

  if (!svg) {
    return (
      <pre className="overflow-x-auto rounded-panel border border-border bg-surface-subtle p-3 font-mono text-[12px] text-text-secondary">
        {chart}
      </pre>
    );
  }

  return (
    <div
      className="overflow-x-auto rounded-panel border border-border bg-surface p-3"
      dangerouslySetInnerHTML={{ __html: svg }}
    />
  );
}
