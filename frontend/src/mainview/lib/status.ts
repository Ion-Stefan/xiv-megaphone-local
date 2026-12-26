import type { ConnectionStatus } from "../../shared/types";
import type { BackendState } from "../api";
import type { Tone } from "../components/Page";

/** How the link to the game is shown: a colour and the key of its label. */
export function gameState(status: ConnectionStatus): {
  tone: Tone;
  label: `app.${ConnectionStatus}`;
} {
  const tone: Tone = status === "connected" ? "good" : status === "connecting" ? "busy" : "idle";
  return { tone, label: `app.${status}` };
}

const ENGINE_LABEL = {
  ready: "app.engineReady",
  starting: "app.engineStarting",
  offline: "app.engineOffline",
} as const;

/** How the speech engine is shown. Until it has been asked once it counts as starting. */
export function engineState(state: BackendState | undefined): {
  tone: Tone;
  label: (typeof ENGINE_LABEL)[BackendState];
} {
  const known = state ?? "starting";
  const tone: Tone = known === "ready" ? "good" : known === "starting" ? "busy" : "bad";
  return { tone, label: ENGINE_LABEL[known] };
}
