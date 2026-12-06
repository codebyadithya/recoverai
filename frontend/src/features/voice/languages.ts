import type { LanguageCode, LanguageInfo, LanguagesResponse } from "../../types/language";

export const DEFAULT_LANGUAGE: LanguageCode = "en-IN";

/** Used for display only when the backend has not told us the name (e.g. a saved session). */
const KNOWN_LABELS: Record<string, string> = {
  "en-IN": "English",
  "kn-IN": "ಕನ್ನಡ (Kannada)",
  "hi-IN": "हिन्दी (Hindi)",
};

export interface LanguageOption {
  code: LanguageCode;
  label: string;
}

export function languageLabel(code: string | null | undefined): string {
  if (!code) return KNOWN_LABELS[DEFAULT_LANGUAGE]!;
  return KNOWN_LABELS[code] ?? code;
}

function optionFor(info: LanguageInfo): LanguageOption {
  const label = info.native_name === info.display_name ? info.display_name : `${info.native_name} (${info.display_name})`;
  return { code: info.language_code as LanguageCode, label };
}

/** Only languages the backend reports as selectable are offered. Nothing is hardcoded as available. */
export function selectableLanguages(data: LanguagesResponse | null): LanguageOption[] {
  if (!data) return [{ code: DEFAULT_LANGUAGE, label: languageLabel(DEFAULT_LANGUAGE) }];
  return data.languages.filter((l) => l.selectable).map(optionFor);
}
