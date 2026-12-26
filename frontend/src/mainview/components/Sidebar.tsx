import { AudioLines, BookA, House, ScrollText, Settings } from "lucide-react";
import { useTranslation } from "react-i18next";
import { NavLink } from "react-router-dom";
import { cn } from "@/lib/utils";
import logoUrl from "../../../art-assets/logo.svg";
import { env } from "../../shared/env";
import { engineState, gameState } from "../lib/status";
import { useBackendHealth } from "../queries/useBackendHealth";
import { useStore } from "../store";
import { AppVersion } from "./AppVersion";
import { StateDot } from "./Page";
import { VolumeControl } from "./VolumeControl";

const navItems = [
  { path: "/", label: "home", icon: House, end: true },
  { path: "/voices", label: "voices", icon: AudioLines },
  { path: "/dictionary", label: "dictionary", icon: BookA },
  { path: "/settings", label: "settings", icon: Settings },
  { path: "/logs", label: "logs", icon: ScrollText, debugOnly: true },
] as const;

export function Sidebar() {
  const { t } = useTranslation();
  const connectionStatus = useStore((state) => state.connectionStatus);
  const { data: backend } = useBackendHealth();
  const game = gameState(connectionStatus);
  const engine = engineState(backend?.state);

  return (
    <aside className="flex h-full w-56 shrink-0 flex-col border-r border-border bg-sidebar">
      <div className="flex items-center gap-3 px-4 pb-5 pt-5">
        <img src={logoUrl} className="size-10" alt="" />
        <div className="flex min-w-0 flex-col">
          <span className="font-display text-[15px] font-semibold leading-tight text-foreground">
            XIV Megaphone
          </span>
          <AppVersion />
        </div>
      </div>

      <nav className="flex-1 space-y-1 px-3">
        {navItems.map((item) => {
          if ("debugOnly" in item && item.debugOnly && !env.VITE_DEBUG) return null;
          return (
            <NavLink
              key={item.path}
              to={item.path}
              end={"end" in item && item.end}
              className={({ isActive }) =>
                cn(
                  "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  isActive
                    ? "bg-primary/12 text-primary"
                    : "text-muted-foreground hover:bg-accent/60 hover:text-foreground",
                )
              }
            >
              <item.icon className="size-4 shrink-0" />
              <span>{t(`app.${item.label}`)}</span>
            </NavLink>
          );
        })}
      </nav>

      <div className="space-y-3 border-t border-border px-4 py-4">
        <VolumeControl />
        <dl className="space-y-1.5 text-xs">
          <div className="flex items-center justify-between gap-2">
            <dt className="text-muted-foreground">{t("app.game")}</dt>
            <dd className="flex items-center gap-1.5 font-medium text-foreground/90">
              <StateDot tone={game.tone} />
              {t(game.label)}
            </dd>
          </div>
          <div
            className="flex items-center justify-between gap-2"
            title={backend?.error ?? backend?.device}
          >
            <dt className="text-muted-foreground">{t("app.speechEngine")}</dt>
            <dd className="flex items-center gap-1.5 font-medium text-foreground/90">
              <StateDot tone={engine.tone} />
              {t(engine.label)}
            </dd>
          </div>
        </dl>
      </div>
    </aside>
  );
}
