"use client";

import React, { useMemo, useState } from "react";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, Search } from "lucide-react";
import { Button } from "./Button";

export interface ColumnDef<T> {
  key: string;
  header: string;
  sortValue?: (row: T) => string | number;
  render: (row: T) => React.ReactNode;
}

export function DataTable<T>({
  rows,
  columns,
  rowKey,
  searchPlaceholder = "Filter rows...",
  searchFilter,
  pageSize = 15,
}: {
  rows: T[];
  columns: ColumnDef<T>[];
  rowKey: (row: T) => string;
  searchPlaceholder?: string;
  searchFilter?: (row: T, query: string) => boolean;
  pageSize?: number;
}) {
  const [query, setQuery] = useState("");
  const [sortKey, setSortKey] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [page, setPage] = useState(0);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q || !searchFilter) return rows;
    return rows.filter((r) => searchFilter(r, q));
  }, [rows, query, searchFilter]);

  const sorted = useMemo(() => {
    if (!sortKey) return filtered;
    const col = columns.find((c) => c.key === sortKey);
    if (!col?.sortValue) return filtered;
    const getter = col.sortValue;
    return [...filtered].sort((a, b) => {
      const va = getter(a);
      const vb = getter(b);
      if (va < vb) return sortDir === "asc" ? -1 : 1;
      if (va > vb) return sortDir === "asc" ? 1 : -1;
      return 0;
    });
  }, [filtered, sortKey, sortDir, columns]);

  const totalPages = Math.max(1, Math.ceil(sorted.length / pageSize));
  const safePage = Math.min(page, totalPages - 1);
  const visible = sorted.slice(safePage * pageSize, (safePage + 1) * pageSize);

  const toggleSort = (key: string) => {
    if (sortKey === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir("asc");
    }
  };

  return (
    <div className="space-y-2">
      {searchFilter ? (
        <div className="relative max-w-sm">
          <Search
            className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-text-muted"
            strokeWidth={1.5}
          />
          <input
            type="search"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(0);
            }}
            placeholder={searchPlaceholder}
            aria-label={searchPlaceholder}
            className="min-h-[44px] w-full rounded-control border border-border bg-surface pl-8 pr-3 text-[16px] text-text placeholder:text-text-muted md:h-9 md:min-h-0 md:text-[13px]"
          />
        </div>
      ) : null}

      <div className="space-y-2.5 md:hidden">
        {visible.map((row) => (
          <div
            key={rowKey(row)}
            className="space-y-2 rounded-panel border border-border bg-surface p-3.5 shadow-elev-1"
          >
            {columns.map((col) => (
              <div key={col.key} className="space-y-0.5">
                <p className="text-[11px] font-semibold uppercase tracking-wide text-text-muted">
                  {col.header}
                </p>
                <div className="text-[13px] text-text">{col.render(row)}</div>
              </div>
            ))}
          </div>
        ))}
      </div>

      <div className="hidden overflow-x-auto rounded-panel border border-border bg-surface shadow-elev-1 md:block">
        <table className="w-full border-collapse text-left text-[13px]">
          <thead className="sticky top-0 bg-surface-subtle text-[12px] font-semibold text-text-secondary">
            <tr>
              {columns.map((col, idx) => (
                <th
                  key={col.key}
                  className={`border-b border-border px-4 py-3 ${
                    idx === 0 ? "sticky left-0 z-10 bg-surface-subtle" : ""
                  }`}
                >
                  {col.sortValue ? (
                    <button
                      type="button"
                      onClick={() => toggleSort(col.key)}
                      className="inline-flex items-center gap-1 hover:text-text"
                    >
                      {col.header}
                      {sortKey === col.key ? (
                        sortDir === "asc" ? (
                          <ArrowUp className="h-3.5 w-3.5" strokeWidth={1.5} />
                        ) : (
                          <ArrowDown className="h-3.5 w-3.5" strokeWidth={1.5} />
                        )
                      ) : null}
                    </button>
                  ) : (
                    col.header
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {visible.map((row) => (
              <tr
                key={rowKey(row)}
                className="group transition-colors duration-[var(--motion-fast)] hover:bg-surface-subtle/60"
              >
                {columns.map((col, idx) => (
                  <td
                    key={col.key}
                    className={`min-h-[52px] px-4 py-3.5 align-top text-text ${
                      idx === 0 ? "sticky left-0 bg-surface group-hover:bg-surface-subtle/60" : ""
                    }`}
                  >
                    {col.render(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {totalPages > 1 ? (
        <div className="flex items-center justify-between text-[12px] text-text-secondary tabular-nums">
          <span>
            Showing {safePage * pageSize + 1} to{" "}
            {Math.min((safePage + 1) * pageSize, sorted.length)} of {sorted.length}
          </span>
          <div className="flex items-center gap-1">
            <Button
              size="sm"
              disabled={safePage === 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              aria-label="Previous page"
            >
              <ChevronLeft className="h-4 w-4" strokeWidth={1.5} />
            </Button>
            <Button
              size="sm"
              disabled={safePage >= totalPages - 1}
              onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
              aria-label="Next page"
            >
              <ChevronRight className="h-4 w-4" strokeWidth={1.5} />
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
