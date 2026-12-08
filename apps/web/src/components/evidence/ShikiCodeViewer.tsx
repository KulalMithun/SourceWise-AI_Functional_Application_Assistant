"use client";

import React, { useEffect, useRef, useState } from "react";
import { codeToTokens, type ThemedToken } from "shiki";
import { ExternalLink } from "lucide-react";
import { useTheme } from "@/lib/theme-context";
import { cn } from "@/lib/utils";

const LANGUAGE_MAP: Record<string, string> = {
  python: "python",
  typescript: "typescript",
  tsx: "tsx",
  javascript: "javascript",
  jsx: "jsx",
  java: "java",
  json: "json",
  yaml: "yaml",
  markdown: "markdown",
};

export function ShikiCodeViewer({
  filePath,
  language,
  content,
  highlightStart,
  highlightEnd,
  permalinkUrl,
  highlightFlashKey,
}: {
  filePath: string;
  language: string;
  content: string;
  highlightStart?: number;
  highlightEnd?: number;
  permalinkUrl?: string | null;
  highlightFlashKey?: number | string;
}) {
  const { theme } = useTheme();
  const [tokenLines, setTokenLines] = useState<ThemedToken[][] | null>(null);
  const [wrapLines, setWrapLines] = useState(false);
  const highlightRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let active = true;
    const lang = LANGUAGE_MAP[language.toLowerCase()] || "text";
    codeToTokens(content, {
      lang: lang as never,
      theme: theme === "dark" ? "github-dark-high-contrast" : "github-light-high-contrast",
    })
      .then((res) => {
        if (active) setTokenLines(res.tokens);
      })
      .catch(() => {
        if (active) setTokenLines(null);
      });
    return () => {
      active = false;
    };
  }, [content, language, theme]);

  useEffect(() => {
    if (highlightRef.current) {
      highlightRef.current.scrollIntoView({ block: "center", behavior: "auto" });
    }
  }, [highlightStart, filePath]);

  const rawLines = content.split("\n");

  return (
    <div className="flex h-full flex-col overflow-hidden rounded-panel border border-border bg-surface">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-surface-subtle px-3 py-2">
        <span className="truncate font-mono text-[12px] text-text">{filePath}</span>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setWrapLines((w) => !w)}
            aria-pressed={wrapLines}
            className="inline-flex min-h-[44px] items-center rounded-control border border-border bg-surface px-2.5 text-[12px] font-medium text-text-secondary hover:text-text sm:min-h-[28px]"
          >
            {wrapLines ? "Wrap: On" : "Wrap: Off"}
          </button>
          {permalinkUrl ? (
            <a
              href={permalinkUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex min-h-[44px] shrink-0 items-center gap-1 text-[12px] font-medium text-accent hover:underline sm:min-h-0"
            >
              Source permalink
              <ExternalLink className="h-3.5 w-3.5" strokeWidth={1.5} />
            </a>
          ) : null}
        </div>
      </div>

      <div
        tabIndex={0}
        role="region"
        aria-label="Verified source code"
        className="flex-1 overflow-auto font-mono text-[12px] leading-5"
      >
        {rawLines.map((lineText, idx) => {
          const lineNo = idx + 1;
          const isHighlighted =
            highlightStart !== undefined &&
            highlightEnd !== undefined &&
            lineNo >= highlightStart &&
            lineNo <= highlightEnd;
          const tokens = tokenLines?.[idx];

          return (
            <div
              key={isHighlighted && highlightFlashKey ? `${lineNo}-${highlightFlashKey}` : lineNo}
              ref={lineNo === highlightStart ? highlightRef : undefined}
              className={cn(
                "flex px-3",
                isHighlighted ? "bg-accent-wash/80 border-l-2 border-accent sw-evidence-flash" : ""
              )}
            >
              <span className="w-10 shrink-0 select-none pr-3 text-right text-text-muted tabular-nums">
                {lineNo}
              </span>
              <span
                className={cn(
                  "text-text",
                  wrapLines ? "whitespace-pre-wrap break-all" : "whitespace-pre"
                )}
              >
                {tokens
                  ? tokens.map((tok, tidx) => (
                      <span key={tidx} style={{ color: tok.color }}>
                        {tok.content}
                      </span>
                    ))
                  : lineText || " "}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
