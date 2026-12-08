"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, Search } from "lucide-react";
import { cn } from "@/lib/utils";

export interface SelectOption {
  value: string;
  label: string;
  hint?: string;
}

export function SelectMenu({
  id,
  ariaLabel,
  value,
  options,
  onChange,
  placeholder = "Select an option...",
  searchable = false,
  searchPlaceholder = "Search...",
  className,
}: {
  id?: string;
  ariaLabel?: string;
  value: string;
  options: SelectOption[];
  onChange: (value: string) => void;
  placeholder?: string;
  searchable?: boolean;
  searchPlaceholder?: string;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const containerRef = useRef<HTMLDivElement | null>(null);
  const searchRef = useRef<HTMLInputElement | null>(null);

  const selectedOption = useMemo(
    () => options.find((opt) => opt.value === value) || null,
    [options, value]
  );

  const showSearch = searchable || options.length > 6;

  const filteredOptions = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return options;
    return options.filter(
      (opt) =>
        opt.label.toLowerCase().includes(q) ||
        opt.value.toLowerCase().includes(q) ||
        (opt.hint && opt.hint.toLowerCase().includes(q))
    );
  }, [options, query]);

  useEffect(() => {
    if (!open) {
      setQuery("");
      return;
    }
    if (showSearch) {
      window.setTimeout(() => searchRef.current?.focus(), 0);
    }
    const onMouseDown = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onMouseDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onMouseDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [open, showSearch]);

  return (
    <div ref={containerRef} className={cn("relative", className)}>
      <button
        id={id}
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className="inline-flex min-h-[44px] sm:min-h-[40px] [@media(pointer:coarse)]:min-h-[44px] w-full items-center justify-between gap-2 rounded-control border border-border bg-surface px-3 text-left text-[14px] font-medium text-text shadow-elev-1 transition-colors duration-[var(--motion-fast)] hover:border-border-strong hover:bg-surface-subtle/60"
      >
        <span className={cn("truncate", !selectedOption ? "text-text-muted" : "")}>
          {ariaLabel ? <span className="sr-only">{ariaLabel}: </span> : null}
          {selectedOption ? selectedOption.label : placeholder}
        </span>
        <ChevronDown
          className={cn(
            "h-4 w-4 shrink-0 text-text-muted transition-transform duration-[var(--motion-fast)]",
            open ? "rotate-180" : ""
          )}
          strokeWidth={1.75}
        />
      </button>

      {open ? (
        <div
          role="listbox"
          aria-label={ariaLabel || placeholder}
          className="sw-accordion-body absolute left-0 top-full z-50 mt-1.5 min-w-full w-max max-w-[min(360px,90vw)] rounded-panel border border-border bg-surface p-1.5 shadow-elev-3"
        >
          {showSearch ? (
            <div className="mb-1.5 px-1 pt-0.5">
              <div className="relative flex items-center">
                <Search
                  className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-text-muted"
                  strokeWidth={1.75}
                />
                <input
                  ref={searchRef}
                  type="search"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder={searchPlaceholder}
                  aria-label={searchPlaceholder}
                  className="min-h-[36px] w-full rounded-control border border-border bg-surface-subtle/60 pl-8 pr-2.5 text-[13px] text-text placeholder:text-text-muted focus:border-accent focus:bg-surface"
                />
              </div>
            </div>
          ) : null}

          <div className="max-h-[240px] overflow-y-auto space-y-0.5">
            {filteredOptions.length === 0 ? (
              <p className="px-2.5 py-2 text-[13px] text-text-muted">No matching options</p>
            ) : (
              filteredOptions.map((opt) => {
                const isSelected = opt.value === value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    role="option"
                    aria-selected={isSelected}
                    onClick={() => {
                      onChange(opt.value);
                      setOpen(false);
                    }}
                    className={cn(
                      "flex min-h-[40px] [@media(pointer:coarse)]:min-h-[44px] w-full items-center justify-between gap-2 rounded-control px-2.5 py-1.5 text-left text-[14px] transition-colors duration-[var(--motion-fast)]",
                      isSelected
                        ? "bg-accent-wash font-semibold text-accent"
                        : "text-text hover:bg-surface-subtle"
                    )}
                  >
                    <span className="min-w-0 flex-1">
                      <span className="block truncate">{opt.label}</span>
                      {opt.hint ? (
                        <span className="block truncate text-[12px] text-text-muted">
                          {opt.hint}
                        </span>
                      ) : null}
                    </span>
                    {isSelected ? (
                      <Check className="h-4 w-4 shrink-0 text-accent" strokeWidth={2} />
                    ) : null}
                  </button>
                );
              })
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}
