/** B7 language capability contract: GET /api/voice/languages (docs/API_CONTRACT.md). */
export type LanguageCode = "en-IN" | "kn-IN" | "hi-IN";

export type LanguageValidationStatus =
  | "DISABLED"
  | "INCOMPLETE"
  | "CONFIGURED"
  | "PROVIDER_VERIFIED"
  | "PROVIDER_MISMATCH"
  | "LIVE_VERIFIED";

export interface LanguageInfo {
  language_code: LanguageCode | (string & {});
  display_name: string;
  native_name: string;
  enabled: boolean;
  /** What the UI may offer: enabled, fully configured and not known to be broken. */
  selectable: boolean;
  validation_status: LanguageValidationStatus | (string & {});
  stt_model: string;
  tts_model: string;
}

export interface LanguagesResponse {
  default_language: LanguageCode | (string & {});
  languages: LanguageInfo[];
}
