import { QueryClientProvider } from "@tanstack/react-query";
import { useEffect } from "react";
import { Outlet } from "react-router-dom";
import {
  getActivePreset,
  getConnectionState,
  getDictionary,
  getPort,
  getPresets,
  getStartOnStartup,
  getVolume,
} from "@/lib/ipc";
import { queryClient } from "@/lib/query-client";
import { AudioPlayer } from "../audio/audio-player";
import { useStore } from "../store";
import { Sidebar } from "./Sidebar";
import { TooltipProvider } from "./ui/tooltip";

export const App: React.FC = () => {
  const {
    setPresets,
    setActivePresetId,
    setConnectionStatus,
    setPort,
    setStartOnStartup,
    setVolume,
    setDictionary,
  } = useStore();

  useEffect(() => {
    Promise.all([
      getPresets(),
      getActivePreset(),
      getConnectionState(),
      getPort(),
      getStartOnStartup(),
      getVolume(),
      getDictionary(),
    ])
      .then(
        ([
          localPresets,
          activePresetId,
          connectionState,
          portResult,
          startupResult,
          volumeResult,
          dictionary,
        ]) => {
          setPresets(localPresets);
          setActivePresetId(activePresetId);
          setConnectionStatus(connectionState.status);
          setPort(portResult.port);
          setStartOnStartup(startupResult.enabled);
          setVolume(volumeResult.volume);
          setDictionary(dictionary);
        },
      )
      .catch((error: unknown) => {
        console.error("Failed to initialize app settings:", error);
      });
  }, [
    setPresets,
    setActivePresetId,
    setConnectionStatus,
    setPort,
    setStartOnStartup,
    setVolume,
    setDictionary,
  ]);

  return (
    <TooltipProvider>
      <QueryClientProvider client={queryClient}>
        <div className="flex h-full overflow-hidden text-foreground">
          <AudioPlayer />
          <Sidebar />
          <main className="app-backdrop min-w-0 flex-1 overflow-y-auto">
            <Outlet />
          </main>
        </div>
      </QueryClientProvider>
    </TooltipProvider>
  );
};
