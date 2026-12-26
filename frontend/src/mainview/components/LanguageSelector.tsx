import { useState } from "react";
import { i18next, synchronizeRendererLanguage } from "@/lib/i18n";
import { supportedLanguages } from "../../shared/i18n/resources";
import type { SupportedLanguage } from "../../shared/i18n/types";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "./ui/select";

const languageNames: Record<SupportedLanguage, string> = {
  en: "English",
  fr: "Français",
  de: "Deutsch",
  ja: "日本語",
};

/** Picks the language of the app's own texts. The label is the caller's, tied by `id`. */
export function LanguageSelector({ id }: { id?: string }) {
  const [changing, setChanging] = useState(false);
  const currentLanguage = (i18next.resolvedLanguage ?? "en") as SupportedLanguage;

  async function handleChange(language: SupportedLanguage) {
    setChanging(true);
    try {
      await synchronizeRendererLanguage(language);
    } finally {
      setChanging(false);
    }
  }

  return (
    <Select value={currentLanguage} onValueChange={handleChange} disabled={changing}>
      <SelectTrigger id={id} size="sm" className="w-36">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {supportedLanguages.map((language) => (
          <SelectItem key={language} value={language}>
            {languageNames[language]}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
