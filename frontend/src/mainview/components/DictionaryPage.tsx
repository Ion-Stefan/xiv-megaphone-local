import {
  ArrowRight,
  BookA,
  FlaskConical,
  Lightbulb,
  Pencil,
  Play,
  Plus,
  Search,
  Square,
  Trash2,
} from "lucide-react";
import { useId, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  applyDictionary,
  type DictionaryEntry,
  findEntry,
  linePieces,
  newEntry,
} from "../../shared/dictionary";
import { playTestLine, replayLine } from "../audio/test-voice";
import { saveDictionary } from "../lib/ipc";
import { useSpeak } from "../lib/speak";
import {
  defaultVoice,
  loadTestVoice,
  saveTestVoice,
  useVoiceCatalog,
  useVoiceNames,
} from "../lib/voice-names";
import { groupsIn, VOICE_SECTIONS } from "../lib/voices";
import { useStore } from "../store";
import { Page, Panel } from "./Page";
import { Badge } from "./ui/badge";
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
import { Switch } from "./ui/switch";
import { WordEditor, type WordEditorTarget } from "./WordEditor";

/**
 * The dictionary: words the voices say wrongly, each with a spelling they say right.
 * Every change is saved at once and applies from the next line the game sends.
 */
export function DictionaryPage() {
  const { t } = useTranslation();
  const dictionary = useStore((state) => state.dictionary);
  const { data: catalog } = useVoiceCatalog();
  const { groupName, voiceName } = useVoiceNames();
  const { playing, error, speak } = useSpeak();
  const ids = { word: useId(), sayAs: useId(), sentence: useId() };

  const [word, setWord] = useState("");
  const [sayAs, setSayAs] = useState("");
  const [search, setSearch] = useState("");
  const [sentence, setSentence] = useState("");
  const [editing, setEditing] = useState<WordEditorTarget | null>(null);
  const [chosenVoice, setChosenVoice] = useState<string | null>(() =>
    loadTestVoice(window.localStorage),
  );

  const voices = catalog?.groups.flatMap((group) => group.voices.map((voice) => voice.id)) ?? [];
  const voice = chosenVoice && voices.includes(chosenVoice) ? chosenVoice : defaultVoice(catalog);

  function say(key: string, text: string) {
    const line = text.trim();
    if (!line) return;
    speak(key, () => (voice ? playTestLine(line, voice) : replayLine({ text: line })));
  }

  const existing = word.trim() ? findEntry(dictionary, word) : undefined;
  const complete = word.trim() !== "" && sayAs.trim() !== "";

  async function add() {
    if (!complete) return;
    const entry = existing
      ? { ...existing, sayAs: sayAs.trim(), enabled: true }
      : newEntry(word, sayAs, globalThis.crypto.randomUUID());
    await saveDictionary(
      existing
        ? dictionary.map((other) => (other.id === existing.id ? entry : other))
        : [...dictionary, entry],
    );
    setWord("");
    setSayAs("");
  }

  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    const sorted = [...dictionary].sort((a, b) => a.word.localeCompare(b.word));
    return q
      ? sorted.filter(
          (entry) => entry.word.toLowerCase().includes(q) || entry.sayAs.toLowerCase().includes(q),
        )
      : sorted;
  }, [dictionary, search]);

  const trial = useMemo(() => linePieces(sentence, dictionary), [sentence, dictionary]);
  const trialChanged = trial.some((piece) => piece.entry);

  return (
    <Page title={t("dictionary.title")} description={t("dictionary.description")}>
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-5">
          <Panel title={t("dictionary.addTitle")} icon={<Plus />}>
            <form
              className="space-y-3"
              onSubmit={(event) => {
                event.preventDefault();
                void add();
              }}
            >
              <div className="grid gap-3 sm:grid-cols-[1fr_auto_1fr] sm:items-end">
                <div className="space-y-1.5">
                  <Label htmlFor={ids.word}>{t("dictionary.word")}</Label>
                  <Input
                    id={ids.word}
                    value={word}
                    onChange={(event) => setWord(event.target.value)}
                    placeholder={t("dictionary.wordPlaceholder")}
                  />
                </div>
                <ArrowRight className="mb-2.5 hidden size-4 text-muted-foreground sm:block" />
                <div className="space-y-1.5">
                  <Label htmlFor={ids.sayAs}>{t("dictionary.sayAs")}</Label>
                  <Input
                    id={ids.sayAs}
                    value={sayAs}
                    onChange={(event) => setSayAs(event.target.value)}
                    placeholder={t("dictionary.sayAsPlaceholder")}
                  />
                </div>
              </div>
              {existing && <p className="text-xs text-warning">{t("dictionary.exists")}</p>}
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={!word.trim()}
                  onClick={() => say("add:written", word)}
                >
                  {playing === "add:written" ? <Square /> : <Play />}
                  {t("dictionary.hearWritten")}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={!sayAs.trim()}
                  onClick={() => say("add:respelled", sayAs)}
                >
                  {playing === "add:respelled" ? <Square /> : <Play />}
                  {t("dictionary.hearRespelled")}
                </Button>
                <Button type="submit" size="sm" className="ml-auto" disabled={!complete}>
                  <Plus />
                  {existing ? t("common.save") : t("dictionary.add")}
                </Button>
              </div>
            </form>
          </Panel>

          <Panel
            title={t("dictionary.words")}
            description={t("dictionary.count", { count: dictionary.length })}
            icon={<BookA />}
            flush
            actions={
              dictionary.length > 0 && (
                <div className="relative w-52">
                  <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
                  <Input
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                    placeholder={t("dictionary.search")}
                    aria-label={t("dictionary.search")}
                    className="h-8 pl-8"
                  />
                </div>
              )
            }
          >
            {error && <p className="px-5 pb-3 text-xs text-destructive">{error}</p>}
            {dictionary.length === 0 ? (
              <div className="px-5 pb-10 pt-6 text-center">
                <p className="text-sm font-medium text-foreground/90">{t("dictionary.empty")}</p>
                <p className="mt-1 text-[13px] text-muted-foreground">
                  {t("dictionary.emptyHint")}
                </p>
              </div>
            ) : shown.length === 0 ? (
              <p className="px-5 pb-8 pt-4 text-center text-[13px] text-muted-foreground">
                {t("dictionary.noMatch")}
              </p>
            ) : (
              <ul className="divide-y divide-border border-t border-border">
                {shown.map((entry) => (
                  <WordRow
                    key={entry.id}
                    entry={entry}
                    playing={playing === entry.id}
                    onHear={() => say(entry.id, entry.sayAs)}
                    onEdit={() => setEditing({ word: entry.word, entryId: entry.id })}
                  />
                ))}
              </ul>
            )}
          </Panel>
        </div>

        <div className="space-y-5">
          <Panel title={t("dictionary.tryTitle")} icon={<FlaskConical />}>
            <div className="space-y-3">
              <textarea
                id={ids.sentence}
                value={sentence}
                onChange={(event) => setSentence(event.target.value)}
                placeholder={t("dictionary.tryPlaceholder")}
                aria-label={t("dictionary.tryTitle")}
                rows={3}
                maxLength={600}
                className="w-full resize-y rounded-md border border-input bg-input/30 px-3 py-2 text-sm outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50"
              />
              {sentence.trim() !== "" && (
                <div className="rounded-md bg-background/50 px-3 py-2.5">
                  <p className="text-xs font-medium text-muted-foreground">
                    {trialChanged ? t("dictionary.tryResult") : t("dictionary.tryUnchanged")}
                  </p>
                  {trialChanged && (
                    <p className="mt-1 text-sm leading-relaxed text-foreground/90">
                      {trial.map((piece) =>
                        piece.entry ? (
                          <mark
                            key={piece.at}
                            className="rounded-sm bg-primary/15 px-0.5 text-primary"
                          >
                            {piece.entry.sayAs}
                          </mark>
                        ) : (
                          <span key={piece.at}>{piece.text}</span>
                        ),
                      )}
                    </p>
                  )}
                </div>
              )}
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={!sentence.trim()}
                onClick={() => say("try", applyDictionary(sentence, dictionary))}
              >
                {playing === "try" ? <Square /> : <Play />}
                {t("dictionary.tryHear")}
              </Button>
            </div>
          </Panel>

          <Panel>
            <div className="flex flex-col gap-1.5">
              <Label>{t("dictionary.testVoice")}</Label>
              <Select
                value={voice ?? ""}
                disabled={!catalog}
                onValueChange={(next) => {
                  setChosenVoice(next);
                  saveTestVoice(window.localStorage, next);
                }}
              >
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={t("speakers.chooseVoice")}>
                    {voice ? voiceName(catalog, voice) : null}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent position="popper" className="max-h-80">
                  {VOICE_SECTIONS.map((section) => (
                    <SelectGroup key={section}>
                      <SelectLabel>{t(`voices.${section}`)}</SelectLabel>
                      {groupsIn(catalog?.groups ?? [], section).map((group) => (
                        <SelectItem key={group.id} value={group.primary}>
                          {groupName(group)}
                        </SelectItem>
                      ))}
                    </SelectGroup>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </Panel>

          <Panel title={t("dictionary.tipsTitle")} icon={<Lightbulb />}>
            <ul className="space-y-2 text-[13px] leading-relaxed text-muted-foreground">
              <li>{t("dictionary.tipSound")}</li>
              <li>{t("dictionary.tipSyllables")}</li>
              <li>{t("dictionary.tipLive")}</li>
            </ul>
          </Panel>
        </div>
      </div>

      <WordEditor target={editing} onClose={() => setEditing(null)} />
    </Page>
  );
}

function WordRow({
  entry,
  playing,
  onHear,
  onEdit,
}: {
  entry: DictionaryEntry;
  playing: boolean;
  onHear: () => void;
  onEdit: () => void;
}) {
  const { t } = useTranslation();
  const dictionary = useStore((state) => state.dictionary);

  const change = (next: DictionaryEntry[]) => void saveDictionary(next);

  return (
    <li className="flex items-center gap-3 px-5 py-2.5">
      <Switch
        size="sm"
        checked={entry.enabled}
        aria-label={t("dictionary.inUse")}
        title={t("dictionary.inUse")}
        onCheckedChange={(enabled) =>
          change(dictionary.map((other) => (other.id === entry.id ? { ...other, enabled } : other)))
        }
      />
      <button
        type="button"
        onClick={onEdit}
        className={`grid min-w-0 flex-1 grid-cols-[1fr_auto_1fr] items-center gap-3 rounded-md py-1 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
          entry.enabled ? "" : "opacity-50"
        }`}
        title={t("dictionary.edit")}
      >
        <span className="truncate text-sm font-medium text-foreground">{entry.word}</span>
        <ArrowRight className="size-3.5 text-muted-foreground" />
        <span className="flex min-w-0 items-center gap-2">
          <span className="truncate text-sm text-primary">{entry.sayAs}</span>
          {entry.matchCase && (
            <Badge
              variant="outline"
              className="text-muted-foreground"
              title={t("dictionary.matchCase")}
            >
              Aa
            </Badge>
          )}
          {!entry.wholeWord && (
            <Badge
              variant="outline"
              className="text-muted-foreground"
              title={t("dictionary.wholeWordHint")}
            >
              a…
            </Badge>
          )}
        </span>
      </button>
      <Button
        type="button"
        size="icon-sm"
        variant={playing ? "default" : "ghost"}
        aria-label={t("dictionary.tryHear")}
        title={t("dictionary.tryHear")}
        disabled={!entry.sayAs}
        onClick={onHear}
      >
        {playing ? <Square className="size-3.5" /> : <Play className="size-3.5" />}
      </Button>
      <Button
        type="button"
        size="icon-sm"
        variant="ghost"
        aria-label={t("dictionary.edit")}
        title={t("dictionary.edit")}
        onClick={onEdit}
      >
        <Pencil className="size-3.5" />
      </Button>
      <Button
        type="button"
        size="icon-sm"
        variant="ghost"
        className="text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
        aria-label={t("dictionary.removeEntry")}
        title={t("dictionary.removeEntry")}
        onClick={() => change(dictionary.filter((other) => other.id !== entry.id))}
      >
        <Trash2 className="size-3.5" />
      </Button>
    </li>
  );
}
