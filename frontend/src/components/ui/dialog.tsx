import { X } from "lucide-react";
import { AlertDialog as A, Dialog as D } from "radix-ui";
import { useState, type ReactNode } from "react";
import { toast } from "sonner";
import { cn } from "@/lib/utils";
import { Button } from "./button";

const overlay =
  "fixed inset-0 z-40 bg-black/40 data-[state=open]:animate-in data-[state=open]:fade-in-0";
const panel =
  "fixed top-1/2 left-1/2 z-50 grid max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] -translate-x-1/2 -translate-y-1/2 gap-4 overflow-y-auto rounded-xl border bg-card p-6 shadow-lg data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95";

export function Dialog({
  open,
  onOpenChange,
  title,
  hint,
  children,
  className,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  hint?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <D.Root open={open} onOpenChange={onOpenChange}>
      <D.Portal>
        <D.Overlay className={overlay} />
        <D.Content
          className={cn(panel, "max-w-lg", className)}
          {...(hint ? {} : { "aria-describedby": undefined })}
        >
          <div className="pr-8">
            <D.Title className="text-lg font-semibold">{title}</D.Title>
            {hint && (
              <D.Description className="mt-1 text-muted-foreground">
                {hint}
              </D.Description>
            )}
          </div>
          {children}
          <D.Close asChild>
            <Button
              variant="ghost"
              size="icon"
              aria-label="Zamknij"
              className="absolute top-3 right-3"
            >
              <X />
            </Button>
          </D.Close>
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

/** A button that asks before it acts. Stays open when the action fails. */
export function Confirm({
  trigger,
  title,
  children,
  action,
  destructive,
  onConfirm,
}: {
  trigger: ReactNode;
  title: string;
  children: ReactNode;
  action: string;
  destructive?: boolean;
  onConfirm: () => Promise<unknown>;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  return (
    <A.Root open={open} onOpenChange={setOpen}>
      <A.Trigger asChild>{trigger}</A.Trigger>
      <A.Portal>
        <A.Overlay className={overlay} />
        <A.Content className={cn(panel, "max-w-md")}>
          <A.Title className="text-lg font-semibold">{title}</A.Title>
          <A.Description asChild>
            <div className="text-muted-foreground">{children}</div>
          </A.Description>
          <div className="flex justify-end gap-2">
            <A.Cancel asChild>
              <Button variant="outline">Anuluj</Button>
            </A.Cancel>
            <Button
              busy={busy}
              variant={destructive ? "destructive" : "default"}
              onClick={async () => {
                setBusy(true);
                try {
                  await onConfirm();
                  setOpen(false);
                } catch (error) {
                  toast.error((error as Error).message);
                } finally {
                  setBusy(false);
                }
              }}
            >
              {action}
            </Button>
          </div>
        </A.Content>
      </A.Portal>
    </A.Root>
  );
}
