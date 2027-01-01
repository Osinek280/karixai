import { useQuery } from "@tanstack/react-query";
import {
  House,
  MessagesSquare,
  Package,
  Search,
  Settings,
  Users,
  type LucideIcon,
} from "lucide-react";
import { NavLink, Outlet, ScrollRestoration } from "react-router";
import { Toaster } from "sonner";
import { api } from "@/lib/api";
import type { Status } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Notice } from "./ui/layout";

const links: { to: string; label: string; icon: LucideIcon }[] = [
  { to: "/", label: "Start", icon: House },
  { to: "/produkty", label: "Produkty", icon: Package },
  { to: "/wyszukiwania", label: "Wyszukiwania", icon: Search },
  { to: "/tworcy", label: "Twórcy", icon: Users },
  { to: "/rozmowy", label: "Rozmowy", icon: MessagesSquare },
  { to: "/ustawienia", label: "Ustawienia", icon: Settings },
];

export function useStatus() {
  return useQuery({
    queryKey: ["status"],
    queryFn: () => api.get<Status>("/status"),
    refetchInterval: 5000,
  });
}

export function Shell() {
  const status = useStatus();
  return (
    <div className="min-h-dvh md:grid md:grid-cols-[13.5rem_1fr]">
      <aside className="sticky top-0 z-30 border-b bg-card md:h-dvh md:border-r md:border-b-0">
        <div className="flex items-center gap-2 px-4 pt-3 md:px-5 md:pt-6">
          <img src="/icon.svg" alt="" className="size-7" />
          <span className="text-base font-semibold">KarixAI</span>
        </div>
        <nav
          aria-label="Główne"
          className="flex gap-1 overflow-x-auto p-2 md:mt-4 md:flex-col md:px-3"
        >
          {links.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                cn(
                  "flex items-center gap-2.5 rounded-md px-3 py-2 whitespace-nowrap text-muted-foreground transition-colors outline-none hover:bg-accent hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50",
                  isActive && "bg-accent font-medium text-foreground",
                )
              }
            >
              <Icon className="size-4" aria-hidden />
              {label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <main className="min-w-0">
        {status.isError && (
          <Notice tone="bad" className="rounded-none">
            {status.error.message}
          </Notice>
        )}
        {status.data && !status.data.worker && (
          <Notice tone="bad" className="rounded-none">
            Praca w tle nie działa, więc wyszukiwania i maile stoją. Uruchom
            aplikację ponownie.
          </Notice>
        )}
        <Outlet />
      </main>
      <Toaster position="bottom-right" richColors closeButton />
      <ScrollRestoration />
    </div>
  );
}
