import { AudioLines, LayoutList, ScrollText, Settings } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useLocation, useNavigate } from "react-router-dom";
import { cn } from "@/lib/utils";
import myIconUrl from "../../../art-assets/icon-wake-256.png";
import { env } from "../../shared/env";
import { DISCORD_INVITE_URL } from "../lib/links";
import { useBackendHealth } from "../queries/useBackendHealth";
import { useStore } from "../store";
import { AppVersion } from "./AppVersion";
import { SimpleIcon } from "./SimpleIcon";
import { Separator } from "./ui/separator";
import { VolumeControl } from "./VolumeControl";

const navItems = [
  { path: "/", label: "presets", icon: LayoutList },
  { path: "/voices", label: "voices", icon: AudioLines },
  { path: "/logs", label: "logs", icon: ScrollText, debugOnly: true },
  { path: "/settings", label: "settings", icon: Settings },
];

export function Sidebar() {
  const { t } = useTranslation();
  const { connectionStatus } = useStore();
  const { data: backend } = useBackendHealth();
  const navigate = useNavigate();
  const location = useLocation();

  const statusConfig = {
    connected: { color: "bg-success", label: t("app.connected"), pulse: false },
    connecting: { color: "bg-warning", label: t("app.connecting"), pulse: true },
    disconnected: {
      color: "bg-muted-foreground",
      label: t("app.disconnected"),
      pulse: false,
    },
  }[connectionStatus];

  // The speech engine runs on this computer; show whether it is up.
  const engineConfig = {
    ready: { color: "bg-success", label: t("app.engineReady"), pulse: false },
    starting: { color: "bg-warning", label: t("app.engineStarting"), pulse: true },
    offline: { color: "bg-destructive", label: t("app.engineOffline"), pulse: false },
  }[backend?.state ?? "starting"];

  return (
    <aside className="flex h-full w-52 shrink-0 flex-col border-r border-border/40 bg-sidebar">
      <div className="flex items-center gap-2.5 px-5 py-5">
        <div className="flex size-12 items-center justify-center rounded-lg bg-primary/10">
          <img src={myIconUrl} className="size-10" alt="" />
        </div>
        <div className="flex flex-col">
          <span className="font-display text-base font-bold leading-tight tracking-wide text-foreground">
            XIV Megaphone
          </span>
          <AppVersion />
        </div>
      </div>

      <div className="px-4 pb-3">
        <div className="flex items-center gap-2 rounded-md bg-secondary/40 px-3 py-1.5">
          <span
            className={cn(
              "size-2 rounded-full",
              statusConfig.color,
              statusConfig.pulse && "animate-pulse-glow",
            )}
          />
          <span className="text-xs font-medium text-muted-foreground">{statusConfig.label}</span>
        </div>
      </div>

      {connectionStatus === "connected" && (
        <div className="px-4 pb-3">
          <VolumeControl />
        </div>
      )}

      <Separator className="bg-border/40" />

      <nav className="flex-1 space-y-0.5 px-3 py-3">
        {navItems.map((item) => {
          if (item.debugOnly && !env.VITE_DEBUG) return null;

          const isActive =
            item.path === "/" ? location.pathname === "/" : location.pathname.startsWith(item.path);

          return (
            <button
              type="button"
              key={item.path}
              onClick={() => navigate(item.path)}
              className={cn(
                "group relative flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-all",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50",
                isActive
                  ? "bg-primary/10 text-primary"
                  : "text-muted-foreground hover:bg-secondary/60 hover:text-foreground",
              )}
            >
              {isActive && (
                <span className="absolute left-0 top-1/2 h-5 w-0.5 -translate-y-1/2 rounded-r-full bg-primary" />
              )}
              <item.icon className="size-4 shrink-0" />
              <span>{t(`app.${item.label}`)}</span>
            </button>
          );
        })}
        <Separator className="mt-4 bg-border/40" />
        <button
          type="button"
          onClick={() => window.electronAPI.shellOpenExternal(DISCORD_INVITE_URL)}
          className={cn(
            "group relative flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-all",
            "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/50",
            "text-muted-foreground hover:bg-secondary/60 hover:text-foreground",
          )}
        >
          <SimpleIcon slug="discord" className="size-4 shrink-0" />
          <span>{t("app.joinDiscord")}</span>
        </button>
      </nav>

      <Separator className="bg-border/40" />

      <div className="px-4 py-4" title={backend?.error ?? backend?.device}>
        <p className="pb-1.5 text-[10px] font-semibold uppercase tracking-widest text-muted-foreground">
          {t("app.speechEngine")}
        </p>
        <div className="flex items-center gap-2 rounded-md bg-secondary/40 px-3 py-1.5">
          <span
            className={cn(
              "size-2 rounded-full",
              engineConfig.color,
              engineConfig.pulse && "animate-pulse-glow",
            )}
          />
          <span className="text-xs font-medium text-muted-foreground">{engineConfig.label}</span>
        </div>
      </div>
    </aside>
  );
}
