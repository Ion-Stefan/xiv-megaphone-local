import { Play, Square, Trash2 } from "lucide-react";
import { useId, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  applyDictionary,
  type DictionaryEntry,
  findEntry,
  sentenceWith,
} from "../../shared/dictionary";
import type { CreateStreamRequest } from "../../shared/models";
import { playTestLine, replayLine } from "../audio/test-voice";
import { saveDictionary } from "../lib/ipc";
import { useSpeak } from "../lib/speak";
import { defaultVoice, loadTestVoice, useVoiceCatalog } from "../lib/voice-names";
import { useStore } from "../store";
import { Button } from "./ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "./ui/dialog";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import { Switch } from "./ui/switch";

export interface WordEditorTarget {
  /** The word to add or change. */
  word: string;
  /** The entry being edited, when it was opened from the dictionary's own list. */
  entryId?: string;
  /** The line the word was picked from: tests then speak that line, in its voice. */
  line?: { written: string; tts: CreateStreamRequest };
}

interface Props {
  /** What to edit; null keeps the dialog closed. */
  target: WordEditorTarget | null;
  onClose: () => void;
}

/** Asks how a word should be said, lets the answer be heard, and keeps it in the dictionary. */
export function WordEditor({ target, onClose }: Props) {
  return (
    <Dialog open={target !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-lg">
        {target && (
          <Editor
            key={`${target.entryId ?? ""}:${target.word}`}
            target={target}
            onClose={onClose}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

function Editor({ target, onClose }: { target: WordEditorTarget; onClose: () => void }) {
  const { t } = useTranslation();
  const dictionary = useStore((state) => state.dictionary);
  const { data: catalog } = useVoiceCatalog();
  const { playing, error, speak, stop } = useSpeak();
  const ids = { word: useId(), sayAs: useId(), whole: useId(), match: useId() };

  const opened = target.entryId
    ? dictionary.find((entry) => entry.id === target.entryId)
    : findEntry(dictionary, target.word);
  const [word, setWord] = useState(opened?.word ?? target.word);
  const [sayAs, setSayAs] = useState(opened?.sayAs ?? "");
  const [wholeWord, setWholeWord] = useState(opened?.wholeWord ?? true);
  const [matchCase, setMatchCase] = useState(opened?.matchCase ?? false);

  // The entry this will be saved as: the one that was opened, or one that has the word already.
  const existing = opened ?? findEntry(dictionary, word);
  const others = dictionary.filter((entry) => entry.id !== existing?.id);
  const candidate: DictionaryEntry = {
    id: existing?.id ?? "new",
    word: word.trim(),
    sayAs: sayAs.trim(),
    wholeWord,
    matchCase,
    enabled: true,
  };
  const complete = candidate.word !== "" && candidate.sayAs !== "";
  // Tests speak the sentence the word is in, in the voice the line had: the word in its
  // place, without the whole speech.
  const sample = target.line ? sentenceWith(target.line.written, candidate) : candidate.word;

  function hear(key: string, entries: DictionaryEntry[]) {
    const text = applyDictionary(sample, entries).trim();
    if (!text) return;
    speak(key, () => {
      if (target.line) return replayLine({ ...target.line.tts, text });
      const voice = loadTestVoice(window.localStorage) ?? defaultVoice(catalog);
      return voice ? playTestLine(text, voice) : replayLine({ text });
    });
  }

  async function save() {
    if (!complete) return;
    stop();
    const entry: DictionaryEntry = {
      ...candidate,
      id: existing?.id ?? globalThis.crypto.randomUUID(),
      enabled: existing?.enabled ?? true,
    };
    await saveDictionary(
      existing
        ? dictionary.map((other) => (other.id === existing.id ? entry : other))
        : [...dictionary, entry],
    );
    onClose();
  }

  async function remove() {
    if (!existing) return;
    stop();
    await saveDictionary(others);
    onClose();
  }

  return (
    <form
      className="space-y-5"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <DialogHeader>
        <DialogTitle>
          {t("dictionary.editorTitle", { word: candidate.word || target.word })}
        </DialogTitle>
        <DialogDescription>{t("dictionary.editorDescription")}</DialogDescription>
      </DialogHeader>

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor={ids.word}>{t("dictionary.word")}</Label>
          <Input
            id={ids.word}
            value={word}
            onChange={(event) => setWord(event.target.value)}
            placeholder={t("dictionary.wordPlaceholder")}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={ids.sayAs}>{t("dictionary.sayAs")}</Label>
          <Input
            id={ids.sayAs}
            value={sayAs}
            onChange={(event) => setSayAs(event.target.value)}
            placeholder={t("dictionary.sayAsPlaceholder")}
            autoFocus
          />
        </div>
      </div>

      {!opened && existing && <p className="text-xs text-warning">{t("dictionary.exists")}</p>}

      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={candidate.word === ""}
          onClick={() => hear("written", others)}
        >
          {playing === "written" ? <Square /> : <Play />}
          {t("dictionary.hearWritten")}
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={!complete}
          onClick={() => hear("respelled", [...others, candidate])}
        >
          {playing === "respelled" ? <Square /> : <Play />}
          {t("dictionary.hearRespelled")}
        </Button>
      </div>
      {error && <p className="text-xs text-destructive">{error}</p>}

      <div className="space-y-3 rounded-lg border border-border bg-background/40 p-3.5">
        <div className="flex items-center justify-between gap-4">
          <div>
            <Label htmlFor={ids.whole} className="cursor-pointer">
              {t("dictionary.wholeWord")}
            </Label>
            <p className="mt-0.5 text-xs text-muted-foreground">{t("dictionary.wholeWordHint")}</p>
          </div>
          <Switch id={ids.whole} checked={wholeWord} onCheckedChange={setWholeWord} />
        </div>
        <div className="flex items-center justify-between gap-4">
          <div>
            <Label htmlFor={ids.match} className="cursor-pointer">
              {t("dictionary.matchCase")}
            </Label>
            <p className="mt-0.5 text-xs text-muted-foreground">{t("dictionary.matchCaseHint")}</p>
          </div>
          <Switch id={ids.match} checked={matchCase} onCheckedChange={setMatchCase} />
        </div>
      </div>

      <DialogFooter className="sm:justify-between">
        {existing ? (
          <Button
            type="button"
            variant="ghost"
            className="text-destructive hover:bg-destructive/10 hover:text-destructive"
            onClick={remove}
          >
            <Trash2 />
            {t("dictionary.removeEntry")}
          </Button>
        ) : (
          <span />
        )}
        <div className="flex gap-2">
          <Button type="button" variant="outline" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button type="submit" disabled={!complete}>
            {t("common.save")}
          </Button>
        </div>
      </DialogFooter>
    </form>
  );
}
