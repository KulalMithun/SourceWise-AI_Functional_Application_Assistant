import React from "react";
import { cn } from "@/lib/utils";

export function Panel({
  className,
  children,
  interactive = false,
  ...rest
}: React.HTMLAttributes<HTMLElement> & { interactive?: boolean }) {
  return (
    <section
      className={cn(
        "rounded-panel border border-border bg-surface text-text shadow-elev-1",
        interactive
          ? "transition-[transform,box-shadow,border-color] duration-[var(--motion-fast)] ease-[var(--motion-ease)] hover:-translate-y-[1.5px] hover:border-border-strong hover:shadow-elev-2"
          : "",
        className
      )}
      {...rest}
    >
      {children}
    </section>
  );
}

export function PanelHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-5 py-3.5">
      <div>
        <h2 className="text-[18px] font-semibold leading-6 text-text">{title}</h2>
        {description ? (
          <p className="mt-0.5 text-[14px] text-text-secondary">{description}</p>
        ) : null}
      </div>
      {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
    </div>
  );
}
