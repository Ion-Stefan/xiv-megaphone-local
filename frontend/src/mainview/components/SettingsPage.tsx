import { Cable, Check, Info, Layers, Plus, SlidersHorizontal, Trash2 } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { useTranslation } from "react-i18next";
import type { Preset } from "../../shared/types";
import {
  deletePreset,
  disconnect,
  reconnect,
  setActivePreset,
  setPort,
  setStartOnStartup,
  updatePreset,
} from "../lib/ipc";
import { formatSpeed } from "../lib/lines";
import { DISCORD_INVITE_URL } from "../lib/links";
import { gameState } from "../lib/status";
import { useStore } from "../store";
import { AppVersion } from "./AppVersion";
import { LanguageSelector } from "./LanguageSelector";
import { Page, Panel, StateDot } from "./Page";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import { Switch } from "./ui/switch";

/** The app itself, the link to the game, and the profiles. */
export function SettingsPage() {
  const { t } = useTranslation();

  return (
    <Page title={t("settings.title")} description={t("settings.description")}>
      <ApplicationPanel />
      <ConnectionPanel />
      <ProfilesPanel />
      <Panel title={t("settings.about")} icon={<Info />}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-sm font-medium text-foreground">
              XIV Megaphone <AppVersion />
            </p>
            <p className="mt-0.5 text-[13px] text-muted-foreground">{t("settings.local")}</p>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => window.electronAPI.shellOpenExternal(DISCORD_INVITE_URL)}
          >
            {t("settings.joinDiscord")}
          </Button>
        </div>
      </Panel>
    </Page>
  );
}

/** One setting: what it is on the left, its control on the right. */
function Row({
  label,
  description,
  htmlFor,
  children,
}: {
  label: string;
  description?: string;
  htmlFor?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex items-center justify-between gap-6 py-3 first:pt-0 last:pb-0">
      <div className="min-w-0">
        <Label htmlFor={htmlFor} className="text-sm font-medium">
          {label}
        </Label>
        {description && <p className="mt-0.5 text-[13px] text-muted-foreground">{description}</p>}
      </div>
      <div className="flex shrink-0 items-center gap-2">{children}</div>
    </div>
  );
}

function ApplicationPanel() {
  const { t } = useTranslation();
  const startOnStartup = useStore((state) => state.startOnStartup);
  const storeSetStartOnStartup = useStore((state) => state.setStartOnStartup);
  const ids = { language: useId(), startup: useId() };

  return (
    <Panel title={t("settings.application")} icon={<SlidersHorizontal />}>
      <div className="divide-y divide-border">
        <Row
          label={t("common.language")}
          description={t("settings.languageDescription")}
          htmlFor={ids.language}
        >
          <LanguageSelector id={ids.language} />
        </Row>
        <Row
          label={t("settings.launchOnStartup")}
          description={t("settings.launchOnStartupDescription")}
          htmlFor={ids.startup}
        >
          <Switch
            id={ids.startup}
            checked={startOnStartup}
            onCheckedChange={(enabled) => {
              storeSetStartOnStartup(enabled);
              void setStartOnStartup(enabled);
            }}
          />
        </Row>
      </div>
    </Panel>
  );
}

function validPort(text: string): number | null {
  const port = Number(text);
  return /^\d+$/.test(text.trim()) && port >= 1 && port <= 65535 ? port : null;
}

function ConnectionPanel() {
  const { t } = useTranslation();
  const connectionStatus = useStore((state) => state.connectionStatus);
  const port = useStore((state) => state.port);
  const storeSetPort = useStore((state) => state.setPort);
  const portId = useId();
  const [portText, setPortText] = useState(String(port));
  const game = gameState(connectionStatus);

  // The stored port arrives a moment after the page: show it once it is known.
  useEffect(() => setPortText(String(port)), [port]);

  const nextPort = validPort(portText);

  async function applyPort() {
    if (nextPort === null) return;
    storeSetPort(nextPort);
    await setPort(nextPort);
    await reconnect();
  }

  return (
    <Panel title={t("settings.connection")} icon={<Cable />}>
      <div className="divide-y divide-border">
        <Row
          label={t("settings.connectionPort")}
          description={t("settings.connectionPortDescription")}
          htmlFor={portId}
        >
          <Input
            id={portId}
            inputMode="numeric"
            value={portText}
            onChange={(event) => setPortText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") void applyPort();
            }}
            aria-invalid={nextPort === null}
            className="h-8 w-24 text-center tabular-nums"
          />
          <Button
            variant="outline"
            size="sm"
            disabled={nextPort === null || nextPort === port}
            onClick={applyPort}
          >
            {t("settings.apply")}
          </Button>
        </Row>
        <Row label={t("app.game")}>
          <span className="flex items-center gap-2 text-sm text-foreground/90">
            <StateDot tone={game.tone} />
            {t(game.label)}
          </span>
          <Button
            variant="outline"
            size="sm"
            disabled={connectionStatus === "connecting"}
            onClick={() => (connectionStatus === "connected" ? disconnect() : reconnect())}
          >
            {connectionStatus === "connected" ? t("settings.disconnect") : t("settings.reconnect")}
          </Button>
        </Row>
      </div>
    </Panel>
  );
}

function ProfilesPanel() {
  const { t } = useTranslation();
  const presets = useStore((state) => state.presets);
  const activePresetId = useStore((state) => state.activePresetId);
  const setActivePresetId = useStore((state) => state.setActivePresetId);
  const setPresets = useStore((state) => state.setPresets);
  const [newName, setNewName] = useState("");

  const inUse = presets.some((preset) => preset.id === activePresetId) ? activePresetId : "default";

  function use(id: string) {
    setActivePresetId(id);
    void setActivePreset(id);
  }

  async function create() {
    const name = newName.trim();
    if (!name) return;
    // A new profile starts as a copy of the one in use, so nothing changes by surprise.
    const base = presets.find((preset) => preset.id === inUse);
    await updatePreset({
      id: globalThis.crypto.randomUUID(),
      name,
      speakingRate: base?.speakingRate ?? 1,
      voiceOverrides: { ...base?.voiceOverrides },
    });
    setNewName("");
  }

  async function remove(id: string) {
    if (id === "default") return;
    setPresets(presets.filter((preset) => preset.id !== id));
    if (inUse === id) setActivePresetId("default");
    await deletePreset(id);
  }

  return (
    <Panel
      title={t("settings.profiles")}
      description={t("settings.profilesDescription")}
      icon={<Layers />}
      flush
    >
      <ul className="divide-y divide-border border-y border-border">
        {presets.map((preset) => (
          <ProfileRow
            key={preset.id}
            preset={preset}
            inUse={preset.id === inUse}
            onUse={() => use(preset.id)}
            onRemove={() => remove(preset.id)}
          />
        ))}
      </ul>
      <form
        className="flex items-center gap-2 px-5 py-4"
        onSubmit={(event) => {
          event.preventDefault();
          void create();
        }}
      >
        <Input
          value={newName}
          onChange={(event) => setNewName(event.target.value)}
          placeholder={t("settings.profileName")}
          aria-label={t("settings.profileName")}
          maxLength={40}
          className="h-8 max-w-64"
        />
        <Button type="submit" variant="outline" size="sm" disabled={!newName.trim()}>
          <Plus />
          {t("settings.profileNew")}
        </Button>
      </form>
    </Panel>
  );
}

function ProfileRow({
  preset,
  inUse,
  onUse,
  onRemove,
}: {
  preset: Preset;
  inUse: boolean;
  onUse: () => void;
  onRemove: () => void;
}) {
  const { t, i18n } = useTranslation();
  const [name, setName] = useState(preset.name);

  useEffect(() => setName(preset.name), [preset.name]);

  function rename() {
    const next = name.trim();
    if (!next) {
      setName(preset.name);
      return;
    }
    if (next !== preset.name) void updatePreset({ ...preset, name: next });
  }

  return (
    <li className="flex items-center gap-3 px-5 py-2.5">
      <Input
        value={name}
        onChange={(event) => setName(event.target.value)}
        onBlur={rename}
        onKeyDown={(event) => {
          if (event.key === "Enter") event.currentTarget.blur();
        }}
        aria-label={t("settings.profileName")}
        maxLength={40}
        className="h-8 max-w-56 border-transparent bg-transparent px-2 font-medium shadow-none hover:border-input focus-visible:border-ring dark:bg-transparent"
      />
      <span className="min-w-0 flex-1 truncate text-[13px] text-muted-foreground">
        {t("settings.profileSummary", {
          count: Object.keys(preset.voiceOverrides).length,
          speed: formatSpeed(preset.speakingRate, i18n.language),
        })}
      </span>
      {inUse ? (
        <Badge className="gap-1 bg-primary/15 text-primary">
          <Check />
          {t("settings.profileInUse")}
        </Badge>
      ) : (
        <Button variant="outline" size="sm" onClick={onUse}>
          {t("settings.profileUse")}
        </Button>
      )}
      <Button
        type="button"
        size="icon-sm"
        variant="ghost"
        className="text-muted-foreground hover:bg-destructive/10 hover:text-destructive disabled:invisible"
        disabled={preset.id === "default"}
        aria-label={t("settings.profileDelete")}
        title={t("settings.profileDelete")}
        onClick={onRemove}
      >
        <Trash2 className="size-3.5" />
      </Button>
    </li>
  );
}
