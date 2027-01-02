import { cva, type VariantProps } from "class-variance-authority";
import { CircleAlert, type LucideIcon } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";
import { cn } from "@/lib/utils";

export function Card({ className, ...props }: ComponentProps<"section">) {
  return (
    <section
      className={cn("min-w-0 rounded-xl border bg-card p-5", className)}
      {...props}
    />
  );
}

export function CardTitle({
  children,
  hint,
  action,
}: {
  children: ReactNode;
  hint?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="mb-4 flex items-start justify-between gap-4">
      <div className="min-w-0">
        <h2 className="text-base font-semibold">{children}</h2>
        {hint && <p className="mt-0.5 text-muted-foreground">{hint}</p>}
      </div>
      {action}
    </div>
  );
}

const badge = cva(
  "inline-flex w-fit shrink-0 items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium whitespace-nowrap [&_svg]:size-3",
  {
    variants: {
      tone: {
        neutral: "bg-muted text-muted-foreground",
        good: "bg-success-soft text-primary",
        warn: "bg-warning-soft text-warning",
        bad: "bg-destructive-soft text-destructive",
      },
    },
    defaultVariants: { tone: "neutral" },
  },
);
export type Tone = NonNullable<VariantProps<typeof badge>["tone"]>;

export function Badge({
  tone,
  className,
  ...props
}: ComponentProps<"span"> & VariantProps<typeof badge>) {
  return <span className={cn(badge({ tone }), className)} {...props} />;
}

export function Notice({
  tone = "warn",
  children,
  action,
  className,
}: {
  tone?: Tone;
  children: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      role={tone === "bad" ? "alert" : "status"}
      className={cn(
        "flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg px-4 py-3",
        {
          neutral: "bg-muted",
          good: "bg-success-soft text-primary",
          warn: "bg-warning-soft text-warning",
          bad: "bg-destructive-soft text-destructive",
        }[tone],
        className,
      )}
    >
      <CircleAlert className="size-4 shrink-0" aria-hidden />
      <div className="min-w-0 flex-1 basis-60">{children}</div>
      {action}
    </div>
  );
}

export function Empty({
  icon: Icon,
  title,
  children,
  action,
}: {
  icon: LucideIcon;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="grid justify-items-center gap-2 rounded-xl border border-dashed px-6 py-14 text-center">
      <Icon className="size-7 text-muted-foreground" aria-hidden />
      <p className="text-base font-medium">{title}</p>
      {children && (
        <p className="max-w-md text-balance text-muted-foreground">
          {children}
        </p>
      )}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function Page({
  title,
  hint,
  action,
  children,
  wide,
}: {
  title: ReactNode;
  hint?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  wide?: boolean;
}) {
  return (
    <div
      className={cn(
        "mx-auto grid w-full min-w-0 grid-cols-[minmax(0,1fr)] gap-6 px-4 py-6 sm:px-8 sm:py-8",
        wide ? "max-w-7xl" : "max-w-5xl",
      )}
    >
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          {hint && <p className="mt-1 text-muted-foreground">{hint}</p>}
        </div>
        {action}
      </header>
      {children}
    </div>
  );
}

export function Loading() {
  return (
    <div className="grid gap-3" aria-busy aria-label="Wczytywanie">
      {[0, 1, 2].map((i) => (
        <div key={i} className="h-20 animate-pulse rounded-xl bg-muted" />
      ))}
    </div>
  );
}
