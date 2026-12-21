import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Hourglass,
  Loader2,
  MessageSquareText,
  Play,
  Plus,
  RotateCcw,
  Search,
  Square,
  Trash2,
  Upload,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { cn } from "@/lib/utils";
import {
  getVoices,
  removeVoiceClip,
  uploadVoiceClip,
  type VoiceCatalog,
  type VoiceGroup,
  type VoiceInfo,
} from "../api";
import { playTestLine, stopTestLine } from "../audio/test-voice";
import {
  characterName,
  groupsIn,
  loadTestText,
  matchesSearch,
  raceName,
  saveTestText,
  titleCase,
  VOICE_SECTIONS,
  type VoiceSection,
  voiceNumber,
} from "../lib/voices";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "./ui/card";
import { Input } from "./ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "./ui/tabs";
import { Tooltip, TooltipContent, TooltipTrigger } from "./ui/tooltip";

const ACCEPTED_FILES = ".wav,.mp3,.flac,.ogg,audio/wav,audio/mpeg,audio/flac,audio/ogg";

interface Problem {
  voice: string;
  message: string;
}

/**
 * Every voice the speech server has: listen to each with a sentence of your own,
 * and replace any of them with a recording.
 */
export function VoicesPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const {
    data: catalog,
    isError,
    isLoading,
  } = useQuery({
    queryKey: ["voices"],
    queryFn: getVoices,
    // While an upload waits for its full-quality version, keep an eye on it.
    refetchInterval: (query) => (query.state.data?.uploads.waiting ? 5_000 : false),
    staleTime: 0,
    retry: false,
  });

  // null = the built-in sentence in the app's language
  const [ownText, setOwnText] = useState<string | null>(() => loadTestText(window.localStorage));
  const text = ownText ?? t("voices.defaultText");
  const [search, setSearch] = useState("");
  const [section, setSection] = useState<VoiceSection>("races");
  const [playing, setPlaying] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const uploadTarget = useRef<string | null>(null);

  useEffect(() => () => stopTestLine(), []);

  const typeNames: Record<string, string> = {
    child: t("voices.types.child"),
    elder: t("voices.types.elder"),
    moogle: t("voices.types.moogle"),
    beastman: t("voices.types.beastman"),
    sprite: t("voices.types.sprite"),
    goblin: t("voices.types.goblin"),
    dragon: t("voices.types.dragon"),
    construct: t("voices.types.construct"),
    imperial: t("voices.types.imperial"),
    villain: t("voices.types.villain"),
    pirate: t("voices.types.pirate"),
    narrator: t("voices.types.narrator"),
  };

  function genderName(gender: string | undefined): string | null {
    if (gender === "male") return t("voices.male");
    if (gender === "female") return t("voices.female");
    return null;
  }

  function groupName(group: VoiceGroup): string {
    if (group.kind === "named") return characterName(group.id);
    const base = group.race
      ? raceName(group.race)
      : (typeNames[group.archetype ?? ""] ?? titleCase(group.archetype ?? group.id));
    const gender = genderName(group.gender);
    return gender ? `${base} · ${gender}` : base;
  }

  function changeText(value: string) {
    setOwnText(value);
    saveTestText(window.localStorage, value);
  }

  function resetText() {
    setOwnText(null);
    saveTestText(window.localStorage, null);
  }

  function play(voiceId: string) {
    if (playing === voiceId) {
      stopTestLine();
      setPlaying(null);
      return;
    }
    if (!text.trim()) return;
    const playback = playTestLine(text.trim(), voiceId);
    if (!playback) return;
    setProblem(null);
    setPlaying(voiceId);
    playback.finished.then((result) => {
      setPlaying((current) => (current === voiceId ? null : current));
      if (result.kind === "errored") {
        setProblem({ voice: voiceId, message: result.error.message });
      }
    });
  }

  function keepGroup(group: VoiceGroup | null) {
    if (group) {
      queryClient.setQueryData<VoiceCatalog>(["voices"], (old) =>
        old ? { ...old, groups: old.groups.map((g) => (g.id === group.id ? group : g)) } : old,
      );
    }
    void queryClient.invalidateQueries({ queryKey: ["voices"] });
  }

  function chooseFile(voiceId: string) {
    uploadTarget.current = voiceId;
    fileInput.current?.click();
  }

  async function fileChosen(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    const voiceId = uploadTarget.current;
    event.target.value = ""; // so that choosing the same file again is noticed
    if (!file || !voiceId) return;
    setProblem(null);
    setBusy(voiceId);
    try {
      keepGroup(await uploadVoiceClip(voiceId, file));
      setBusy(null);
      play(voiceId); // hear the result straight away
    } catch (error) {
      setBusy(null);
      setProblem({
        voice: voiceId,
        message: error instanceof Error ? error.message : String(error),
      });
    }
  }

  async function removeUpload(voiceId: string) {
    setProblem(null);
    setBusy(voiceId);
    if (playing === voiceId) stopTestLine();
    try {
      keepGroup(await removeVoiceClip(voiceId));
    } catch (error) {
      setProblem({
        voice: voiceId,
        message: error instanceof Error ? error.message : String(error),
      });
    } finally {
      setBusy(null);
    }
  }

  function sourceBadge(voice: VoiceInfo) {
    const config = {
      clip: { label: t("voices.sourceClip"), hint: t("voices.sourceClipHint"), tone: "secondary" },
      standin: {
        label: t("voices.sourceStandin"),
        hint: t("voices.sourceStandinHint"),
        tone: "outline",
      },
      upload: {
        label: t("voices.sourceUpload"),
        hint: t("voices.sourceUploadHint"),
        tone: "default",
      },
    } as const;
    const { label, hint, tone } = config[voice.source] ?? config.clip;
    return (
      <Tooltip>
        <TooltipTrigger asChild>
          <Badge variant={tone}>{label}</Badge>
        </TooltipTrigger>
        <TooltipContent className="max-w-64">{hint}</TooltipContent>
      </Tooltip>
    );
  }

  function voiceRow(voice: VoiceInfo) {
    const isPlaying = playing === voice.id;
    const isBusy = busy === voice.id;
    return (
      <div key={voice.id} className="px-4 py-2.5">
        <div className="flex items-center gap-2">
          <Button
            type="button"
            size="icon-sm"
            variant={isPlaying ? "default" : "outline"}
            aria-label={isPlaying ? t("voices.stop") : t("voices.play")}
            title={isPlaying ? t("voices.stop") : t("voices.play")}
            disabled={isBusy || !text.trim()}
            onClick={() => play(voice.id)}
          >
            {isPlaying ? <Square className="size-3.5" /> : <Play className="size-3.5" />}
          </Button>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-sm font-medium text-foreground">
                {t("voices.voiceNumber", { number: voiceNumber(voice.id) })}
              </span>
              {sourceBadge(voice)}
              {voice.quality === "quick" && (
                <Tooltip>
                  <TooltipTrigger asChild>
                    <Badge variant="outline" className="border-warning/50 text-warning">
                      <Hourglass />
                      {t("voices.quick")}
                    </Badge>
                  </TooltipTrigger>
                  <TooltipContent className="max-w-72">{t("voices.quickHint")}</TooltipContent>
                </Tooltip>
              )}
            </div>
            <span className="font-mono text-[11px] text-muted-foreground">{voice.id}</span>
          </div>
          {isBusy ? (
            <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Loader2 className="size-3.5 animate-spin" />
              {t("voices.uploading")}
            </span>
          ) : (
            <>
              <Button
                type="button"
                size="icon-sm"
                variant="ghost"
                aria-label={t("voices.replace")}
                title={t("voices.replace")}
                onClick={() => chooseFile(voice.id)}
              >
                <Upload className="size-3.5" />
              </Button>
              {voice.source === "upload" && (
                <Button
                  type="button"
                  size="icon-sm"
                  variant="ghost"
                  aria-label={voice.replaces ? t("voices.restore") : t("voices.remove")}
                  title={voice.replaces ? t("voices.restore") : t("voices.remove")}
                  onClick={() => removeUpload(voice.id)}
                >
                  {voice.replaces ? (
                    <RotateCcw className="size-3.5" />
                  ) : (
                    <Trash2 className="size-3.5" />
                  )}
                </Button>
              )}
            </>
          )}
        </div>
        {problem?.voice === voice.id && (
          <p className="mt-1.5 text-xs text-destructive">{problem.message}</p>
        )}
      </div>
    );
  }

  function groupCard(group: VoiceGroup) {
    const name = groupName(group);
    const borrowed = catalog?.groups.find((g) => g.id === group.borrow);
    const usesBorrowed = borrowed && group.voices.every((voice) => voice.source !== "upload");
    return (
      <Card key={group.id} className="gap-0 overflow-hidden py-0">
        <CardHeader className="gap-0.5 border-b border-border/40 bg-secondary/20 px-4 py-3">
          <CardTitle className="flex items-center justify-between gap-2 text-sm">
            <span>{name}</span>
            {catalog?.default === group.id && (
              <Badge variant="outline">{t("voices.defaultVoice")}</Badge>
            )}
          </CardTitle>
          {usesBorrowed && (
            <CardDescription className="text-xs">
              {t("voices.borrowed", { group: groupName(borrowed) })}
            </CardDescription>
          )}
          {group.kind === "named" && group.speakers.length > 1 && (
            <CardDescription className="text-xs">
              {t("voices.speakers", { names: group.speakers.map(titleCase).join(", ") })}
            </CardDescription>
          )}
        </CardHeader>
        <CardContent className="divide-y divide-border/30 px-0">
          {group.voices.map(voiceRow)}
          {group.next && (
            <div className="px-4 py-2">
              <Button
                type="button"
                size="xs"
                variant="ghost"
                className="text-muted-foreground"
                disabled={busy === group.next}
                onClick={() => group.next && chooseFile(group.next)}
              >
                {busy === group.next ? <Loader2 className="animate-spin" /> : <Plus />}
                {t("voices.add")}
              </Button>
              {problem?.voice === group.next && (
                <p className="mt-1.5 text-xs text-destructive">{problem.message}</p>
              )}
            </div>
          )}
        </CardContent>
      </Card>
    );
  }

  const groups = catalog?.groups ?? [];
  const visible = (which: VoiceSection) =>
    groupsIn(groups, which).filter((group) => matchesSearch(group, groupName(group), search));

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-6 animate-fade-in-up">
      <div>
        <h1 className="font-display text-2xl font-bold text-foreground">{t("voices.title")}</h1>
        <p className="mt-1 text-sm text-muted-foreground">{t("voices.description")}</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <MessageSquareText className="size-4 text-primary" />
            {t("voices.testText")}
          </CardTitle>
          <CardDescription>{t("voices.testTextDescription")}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-2">
          <textarea
            value={text}
            onChange={(event) => changeText(event.target.value)}
            placeholder={t("voices.testTextPlaceholder")}
            rows={3}
            maxLength={600}
            className={cn(
              "w-full resize-y rounded-md border border-input bg-transparent px-3 py-2 text-sm shadow-xs outline-none",
              "placeholder:text-muted-foreground dark:bg-input/30",
              "focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50",
            )}
          />
          <div className="flex items-center justify-between gap-3">
            <p className="text-xs text-muted-foreground">{t("voices.uploadHint")}</p>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={ownText === null}
              onClick={resetText}
            >
              <RotateCcw className="size-3.5" />
              {t("voices.resetText")}
            </Button>
          </div>
        </CardContent>
      </Card>

      {catalog && catalog.uploads.waiting > 0 && (
        <div className="flex items-start gap-2.5 rounded-lg border border-warning/40 bg-warning/5 px-4 py-3 text-sm">
          {catalog.uploads.state === "encoding" ? (
            <Loader2 className="mt-0.5 size-4 shrink-0 animate-spin text-warning" />
          ) : (
            <Hourglass className="mt-0.5 size-4 shrink-0 text-warning" />
          )}
          <p className="text-muted-foreground">
            {catalog.uploads.state === "encoding"
              ? t("voices.uploadsEncoding")
              : t("voices.uploadsWaiting", { count: catalog.uploads.waiting })}
          </p>
        </div>
      )}

      {isLoading && <p className="text-sm text-muted-foreground">{t("common.loading")}</p>}
      {isError && !catalog && (
        <p className="text-sm text-muted-foreground">{t("voices.engineOffline")}</p>
      )}

      {catalog && (
        <Tabs value={section} onValueChange={(value) => setSection(value as VoiceSection)}>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <TabsList variant="line">
              {VOICE_SECTIONS.map((which) => (
                <TabsTrigger key={which} value={which} className="gap-2">
                  {t(`voices.${which}`)}
                  <span className="text-xs text-muted-foreground">{visible(which).length}</span>
                </TabsTrigger>
              ))}
            </TabsList>
            <div className="relative w-56">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder={t("voices.search")}
                className="pl-8"
              />
            </div>
          </div>
          {VOICE_SECTIONS.map((which) => (
            <TabsContent key={which} value={which}>
              {visible(which).length === 0 ? (
                <p className="py-10 text-center text-sm text-muted-foreground">
                  {t("voices.empty")}
                </p>
              ) : (
                <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                  {visible(which).map(groupCard)}
                </div>
              )}
            </TabsContent>
          ))}
        </Tabs>
      )}

      <input
        ref={fileInput}
        type="file"
        accept={ACCEPTED_FILES}
        className="hidden"
        onChange={fileChosen}
      />
    </div>
  );
}
