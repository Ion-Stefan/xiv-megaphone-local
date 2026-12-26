import { Play, Plus, Square, Trash2 } from "lucide-react";
import { useId, useState } from "react";
import { useTranslation } from "react-i18next";
import type { VoiceCatalog } from "../api";
import { playTestLine } from "../audio/test-voice";
import { updatePreset } from "../lib/ipc";
import { speakerName } from "../lib/lines";
import { useSpeak } from "../lib/speak";
import { useVoiceNames } from "../lib/voice-names";
import { groupsIn, loadTestText, VOICE_SECTIONS } from "../lib/voices";
import { activePreset, useStore } from "../store";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from "./ui/select";

/**
 * The voices the user chose themselves for speakers they name. They are kept in the
 * profile in use and win over everything the speech server would pick on its own.
 */
export function SpeakerVoices({ catalog }: { catalog: VoiceCatalog }) {
  const { t } = useTranslation();
  const presets = useStore((state) => state.presets);
  const activePresetId = useStore((state) => state.activePresetId);
  const preset = activePreset({ presets, activePresetId });
  const { playing, error, speak } = useSpeak();
  const ids = { speaker: useId(), voice: useId() };
  const [speaker, setSpeaker] = useState("");
  const [voice, setVoice] = useState("");

  if (!preset) return null;
  const chosen = Object.entries(preset.voiceOverrides).sort(([a], [b]) => a.localeCompare(b));
  const text = loadTestText(window.localStorage) ?? t("voices.defaultText");

  const save = (voiceOverrides: Record<string, string>) =>
    void updatePreset({ ...preset, voiceOverrides });

  function add() {
    const name = speaker.trim().toLowerCase();
    if (!name || !voice) return;
    save({ ...preset?.voiceOverrides, [name]: voice });
    setSpeaker("");
    setVoice("");
  }

  function without(name: string): Record<string, string> {
    const rest = { ...preset?.voiceOverrides };
    delete rest[name];
    return rest;
  }

  return (
    <div className="space-y-4">
      <p className="max-w-3xl text-[13px] leading-relaxed text-muted-foreground">
        {t("speakers.description", { profile: preset.name })} {t("speakers.special")}
      </p>

      <form
        className="grid gap-3 rounded-xl border border-border bg-card p-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end"
        onSubmit={(event) => {
          event.preventDefault();
          add();
        }}
      >
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={ids.speaker}>{t("speakers.speaker")}</Label>
          <Input
            id={ids.speaker}
            value={speaker}
            onChange={(event) => setSpeaker(event.target.value)}
            placeholder={t("speakers.speakerPlaceholder")}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={ids.voice}>{t("speakers.voice")}</Label>
          <VoiceSelect id={ids.voice} catalog={catalog} value={voice} onChange={setVoice} />
        </div>
        <Button type="submit" disabled={!speaker.trim() || !voice}>
          <Plus />
          {t("speakers.add")}
        </Button>
      </form>

      {error && <p className="text-xs text-destructive">{error}</p>}

      {chosen.length === 0 ? (
        <p className="py-8 text-center text-[13px] text-muted-foreground">{t("speakers.empty")}</p>
      ) : (
        <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-card">
          {chosen.map(([name, voiceId]) => (
            <li key={name} className="flex items-center gap-3 px-4 py-2.5">
              <span className="w-1/3 min-w-0 truncate text-sm font-medium text-foreground">
                {speakerName(name)}
              </span>
              <div className="min-w-0 flex-1">
                <VoiceSelect
                  catalog={catalog}
                  value={voiceId}
                  ariaLabel={t("speakers.voice")}
                  onChange={(next) => save({ ...preset.voiceOverrides, [name]: next })}
                />
              </div>
              <Button
                type="button"
                size="icon-sm"
                variant={playing === name ? "default" : "outline"}
                aria-label={t("voices.play")}
                title={t("voices.play")}
                onClick={() => speak(name, () => playTestLine(text, voiceId))}
              >
                {playing === name ? <Square className="size-3.5" /> : <Play className="size-3.5" />}
              </Button>
              <Button
                type="button"
                size="icon-sm"
                variant="ghost"
                className="text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                aria-label={t("common.remove")}
                title={t("common.remove")}
                onClick={() => save(without(name))}
              >
                <Trash2 className="size-3.5" />
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function VoiceSelect({
  id,
  catalog,
  value,
  ariaLabel,
  onChange,
}: {
  id?: string;
  catalog: VoiceCatalog;
  value: string;
  ariaLabel?: string;
  onChange: (voice: string) => void;
}) {
  const { t } = useTranslation();
  const { groupName, voiceName } = useVoiceNames();
  const known = catalog.groups.some(
    (group) => group.id === value || group.voices.some((voice) => voice.id === value),
  );

  return (
    <Select value={value} onValueChange={onChange}>
      <SelectTrigger id={id} className="w-full" aria-label={ariaLabel}>
        <SelectValue placeholder={t("speakers.chooseVoice")}>
          {value
            ? known
              ? voiceName(catalog, value)
              : t("speakers.unknownVoice", { voice: value })
            : null}
        </SelectValue>
      </SelectTrigger>
      <SelectContent position="popper" className="max-h-80">
        {VOICE_SECTIONS.map((section) => (
          <SelectGroup key={section}>
            <SelectLabel>{t(`voices.${section}`)}</SelectLabel>
            {groupsIn(catalog.groups, section).flatMap((group) =>
              group.voices.map((voice) => (
                <SelectItem key={voice.id} value={voice.id}>
                  {group.voices.length > 1
                    ? `${groupName(group)} · ${t("voices.voiceNumber", { number: voice.id.split("_").pop() })}`
                    : groupName(group)}
                </SelectItem>
              )),
            )}
          </SelectGroup>
        ))}
      </SelectContent>
    </Select>
  );
}
