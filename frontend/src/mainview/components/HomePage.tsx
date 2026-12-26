import { Gamepad2, Gauge, MessagesSquare, Play, Sparkles, Square, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { applyDictionary, type DictionaryEntry, linePieces } from "../../shared/dictionary";
import { replayLine } from "../audio/test-voice";
import { disconnect, reconnect, setActivePreset, updatePreset } from "../lib/ipc";
import { formatSpeed, type SpokenLine, speakerName } from "../lib/lines";
import { useSpeak } from "../lib/speak";
import { engineState, gameState } from "../lib/status";
import { useVoiceCatalog, useVoiceNames } from "../lib/voice-names";
import { useBackendHealth } from "../queries/useBackendHealth";
import { activePreset, useStore } from "../store";
import { Page, Panel, StateDot, type Tone } from "./Page";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "./ui/select";
import { Slider } from "./ui/slider";
import { VolumeControl } from "./VolumeControl";
import { WordEditor, type WordEditorTarget } from "./WordEditor";

const MIN_SPEED = 0.5;
const MAX_SPEED = 2;

/** The first page: what is running, how the voices speak, and what they said last. */
export function HomePage() {
  const { t } = useTranslation();
  const connectionStatus = useStore((state) => state.connectionStatus);
  const port = useStore((state) => state.port);
  const { data: backend } = useBackendHealth();
  const [editing, setEditing] = useState<WordEditorTarget | null>(null);

  const game = gameState(connectionStatus);
  const engine = engineState(backend?.state);
  const engineHint =
    backend?.state === "ready"
      ? t("home.engine.readyHint", {
          count: backend.voices ?? 0,
          device: backend.device ?? t("home.engine.thisComputer"),
        })
      : backend?.state === "offline"
        ? (backend.error ?? t("home.engine.offlineHint"))
        : t("home.engine.startingHint");

  return (
    <Page title={t("home.title")} description={t("home.description")}>
      <div className="grid gap-5 lg:grid-cols-[1fr_1fr_1.25fr]">
        <StatusPanel
          icon={<Gamepad2 />}
          title={t("app.game")}
          tone={game.tone}
          state={t(game.label)}
          hint={t(`home.game.${connectionStatus}Hint`, { port })}
        >
          <Button
            variant="outline"
            size="sm"
            disabled={connectionStatus === "connecting"}
            onClick={() => (connectionStatus === "connected" ? disconnect() : reconnect())}
          >
            {connectionStatus === "connected"
              ? t("home.game.disconnect")
              : t("home.game.reconnect")}
          </Button>
        </StatusPanel>

        <StatusPanel
          icon={<Sparkles />}
          title={t("app.speechEngine")}
          tone={engine.tone}
          state={t(engine.label)}
          hint={engineHint}
        />

        <SoundPanel />
      </div>

      <LastSpoken onWord={setEditing} />
      <WordEditor target={editing} onClose={() => setEditing(null)} />
    </Page>
  );
}

function StatusPanel({
  icon,
  title,
  tone,
  state,
  hint,
  children,
}: {
  icon: React.ReactNode;
  title: string;
  tone: Tone;
  state: string;
  hint: string;
  children?: React.ReactNode;
}) {
  return (
    <Panel title={title} icon={icon} className="flex flex-col">
      <div className="flex items-center gap-2.5">
        <StateDot tone={tone} className="size-2.5" />
        <span className="font-display text-xl font-semibold text-foreground">{state}</span>
      </div>
      <p className="mt-2 text-[13px] leading-relaxed text-muted-foreground">{hint}</p>
      {children && <div className="mt-4">{children}</div>}
    </Panel>
  );
}

function SoundPanel() {
  const { t, i18n } = useTranslation();
  const presets = useStore((state) => state.presets);
  const activePresetId = useStore((state) => state.activePresetId);
  const setActivePresetId = useStore((state) => state.setActivePresetId);
  const preset = activePreset({ presets, activePresetId });
  const [speed, setSpeed] = useState(preset?.speakingRate ?? 1);

  // Follow the profile when another one is chosen or it changes elsewhere.
  useEffect(() => {
    if (preset) setSpeed(preset.speakingRate);
  }, [preset]);

  return (
    <Panel title={t("home.sound.title")} icon={<Gauge />}>
      <div className="space-y-4">
        <div>
          <p className="mb-2 text-[13px] font-medium text-foreground">{t("common.volume")}</p>
          <VolumeControl />
        </div>
        <div>
          <div className="mb-2 flex items-baseline justify-between">
            <p className="text-[13px] font-medium text-foreground">{t("home.sound.speed")}</p>
            <span className="text-xs tabular-nums text-muted-foreground">
              {t("home.sound.speedValue", { speed: formatSpeed(speed, i18n.language) })}
            </span>
          </div>
          <Slider
            min={MIN_SPEED}
            max={MAX_SPEED}
            step={0.05}
            value={[speed]}
            markAt={(1 - MIN_SPEED) / (MAX_SPEED - MIN_SPEED)}
            disabled={!preset}
            onValueChange={([value]) => setSpeed(value)}
            onValueCommit={([value]) => {
              if (preset) void updatePreset({ ...preset, speakingRate: value });
            }}
            aria-label={t("home.sound.speed")}
          />
          <p className="mt-2 text-xs text-muted-foreground">{t("home.sound.speedHint")}</p>
        </div>
        {presets.length > 1 && preset && (
          <div className="flex items-center justify-between gap-3">
            <p className="text-[13px] font-medium text-foreground">{t("home.sound.profile")}</p>
            <Select
              value={preset.id}
              onValueChange={(id) => {
                setActivePresetId(id);
                void setActivePreset(id);
              }}
            >
              <SelectTrigger size="sm" className="min-w-36">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {presets.map((other) => (
                  <SelectItem key={other.id} value={other.id}>
                    {other.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        )}
      </div>
    </Panel>
  );
}

function LastSpoken({ onWord }: { onWord: (target: WordEditorTarget) => void }) {
  const { t } = useTranslation();
  const lines = useStore((state) => state.lines);
  const clearLines = useStore((state) => state.clearLines);
  const dictionary = useStore((state) => state.dictionary);
  const { data: catalog } = useVoiceCatalog();
  const { voiceName } = useVoiceNames();
  const { playing, error, speak } = useSpeak();

  return (
    <Panel
      title={t("home.lines.title")}
      description={t("home.lines.description")}
      icon={<MessagesSquare />}
      flush
      actions={
        lines.length > 0 && (
          <Button variant="ghost" size="sm" className="text-muted-foreground" onClick={clearLines}>
            <Trash2 />
            {t("home.lines.clear")}
          </Button>
        )
      }
    >
      {error && <p className="px-5 pb-3 text-xs text-destructive">{error}</p>}
      {lines.length === 0 ? (
        <div className="px-5 pb-10 pt-6 text-center">
          <p className="text-sm font-medium text-foreground/90">{t("home.lines.empty")}</p>
          <p className="mt-1 text-[13px] text-muted-foreground">{t("home.lines.emptyHint")}</p>
        </div>
      ) : (
        <ul className="divide-y divide-border border-t border-border">
          {lines.map((line) => (
            <li key={line.id} className="flex gap-3 px-5 py-3.5">
              <Button
                type="button"
                size="icon-sm"
                variant={playing === line.id ? "default" : "outline"}
                className="mt-0.5 shrink-0"
                aria-label={playing === line.id ? t("home.lines.stop") : t("home.lines.replay")}
                title={playing === line.id ? t("home.lines.stop") : t("home.lines.replay")}
                onClick={() =>
                  speak(line.id, () =>
                    replayLine({ ...line.tts, text: applyDictionary(line.written, dictionary) }),
                  )
                }
              >
                {playing === line.id ? (
                  <Square className="size-3.5" />
                ) : (
                  <Play className="size-3.5" />
                )}
              </Button>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="text-[13px] font-semibold text-foreground">
                    {speakerName(line.speaker) || t("home.lines.noName")}
                  </span>
                  {line.audioClass === "chat" && (
                    <Badge variant="outline" className="text-muted-foreground">
                      {t("home.lines.chat")}
                    </Badge>
                  )}
                  {line.voice && (
                    <Badge variant="secondary" className="font-normal text-muted-foreground">
                      {voiceName(catalog, line.voice)}
                    </Badge>
                  )}
                  <time className="ml-auto text-xs tabular-nums text-muted-foreground">
                    {new Date(line.at).toLocaleTimeString([], {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </time>
                </div>
                <LineText line={line} dictionary={dictionary} onWord={onWord} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

const WORD_BUTTON =
  "rounded-sm px-0.5 -mx-0.5 text-left transition-colors hover:bg-primary/15 hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

/** A line with every word clickable; words the dictionary rewrites are marked. */
function LineText({
  line,
  dictionary,
  onWord,
}: {
  line: SpokenLine;
  dictionary: DictionaryEntry[];
  onWord: (target: WordEditorTarget) => void;
}) {
  const { t } = useTranslation();
  const pieces = useMemo(() => linePieces(line.written, dictionary), [line.written, dictionary]);
  const context = { written: line.written, tts: line.tts };

  return (
    <p className="mt-1 text-sm leading-relaxed text-foreground/85">
      {pieces.map((piece) => {
        const entry = piece.entry;
        if (entry) {
          return (
            <button
              type="button"
              key={piece.at}
              className={`${WORD_BUTTON} text-primary underline decoration-primary/50 decoration-dotted underline-offset-4`}
              title={t("home.lines.saidAs", { sayAs: entry.sayAs })}
              onClick={() => onWord({ word: entry.word, entryId: entry.id, line: context })}
            >
              {piece.text}
            </button>
          );
        }
        if (!piece.isWord) return <span key={piece.at}>{piece.text}</span>;
        return (
          <button
            type="button"
            key={piece.at}
            className={WORD_BUTTON}
            title={t("home.lines.fixWord", { word: piece.text })}
            onClick={() => onWord({ word: piece.text, line: context })}
          >
            {piece.text}
          </button>
        );
      })}
    </p>
  );
}
