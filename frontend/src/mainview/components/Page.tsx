import type * as React from "react";
import { cn } from "@/lib/utils";

interface PageProps {
  title: string;
  description?: string;
  /** Shown at the right of the title. */
  actions?: React.ReactNode;
  children: React.ReactNode;
}

/** A page of the app: its heading, then its panels. */
export function Page({ title, description, actions, children }: PageProps) {
  return (
    <div className="mx-auto w-full max-w-5xl px-8 pb-10 pt-8 animate-rise">
      <header className="mb-6 flex items-end justify-between gap-6">
        <div className="min-w-0">
          <h1 className="font-display text-[26px] font-semibold leading-tight text-foreground">
            {title}
          </h1>
          {description && (
            <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-muted-foreground">
              {description}
            </p>
          )}
        </div>
        {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
      </header>
      <div className="space-y-5">{children}</div>
    </div>
  );
}

interface PanelProps extends Omit<React.ComponentProps<"section">, "title"> {
  title?: React.ReactNode;
  description?: React.ReactNode;
  icon?: React.ReactNode;
  /** Shown at the right of the panel's title. */
  actions?: React.ReactNode;
  /** Leave the body without padding, for lists that run edge to edge. */
  flush?: boolean;
}

/** A titled box on a page. */
export function Panel({
  title,
  description,
  icon,
  actions,
  flush,
  className,
  children,
  ...props
}: PanelProps) {
  return (
    <section
      className={cn("rounded-xl border border-border bg-card shadow-sm shadow-black/20", className)}
      {...props}
    >
      {(title || actions) && (
        <div className="flex items-start justify-between gap-4 px-5 pt-4 pb-3">
          <div className="min-w-0">
            <h2 className="flex items-center gap-2 font-display text-[15px] font-semibold text-foreground">
              {icon && <span className="text-primary [&_svg]:size-4">{icon}</span>}
              {title}
            </h2>
            {description && (
              <p className="mt-1 text-[13px] leading-relaxed text-muted-foreground">
                {description}
              </p>
            )}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
        </div>
      )}
      <div className={cn(!flush && "px-5 pb-5", !title && !actions && !flush && "pt-5")}>
        {children}
      </div>
    </section>
  );
}

type Tone = "good" | "busy" | "bad" | "idle";

const DOT: Record<Tone, string> = {
  good: "bg-success",
  busy: "bg-warning animate-breathe",
  bad: "bg-destructive",
  idle: "bg-muted-foreground/60",
};

/** A coloured dot for a state: up, settling, down, or simply off. */
export function StateDot({ tone, className }: { tone: Tone; className?: string }) {
  return (
    <span aria-hidden="true" className={cn("size-2 shrink-0 rounded-full", DOT[tone], className)} />
  );
}

export type { Tone };
