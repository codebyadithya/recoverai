# Multilingual voice (B7): English, Kannada, Hindi

HeyKoala remains the voice orchestrator. RecoverAI only returns HeyKoala's documented `stt_config` / `tts_config` per language; Sarvam speech models run **inside HeyKoala**. There is no Sarvam SDK, no `SARVAM_API_KEY`, and no second voice pipeline.

## Verification status (be precise about what is proven)
| Level | English `en-IN` | Kannada `kn-IN` | Hindi `hi-IN` |
|---|---|---|---|
| Implemented | yes | yes | yes (**disabled by default**) |
| Mock-tested (profiles, callbacks, persistence, UTF-8, analysis) | yes | yes | yes |
| **Provider-capability-verified** (read-only, against the real HeyKoala API, see below) | yes | yes | yes |
| **Live conversation-verified** (a human spoke and listened) | **no** | **no** | **no** |

Provider-capability verification proves HeyKoala lists the models, languages and voices. It does **not** prove recognition accuracy, voice quality or naturalness. Nothing is "live-verified" until a person completes the checklist at the end of this document and the language is listed in `HEYKOALA_LIVE_VERIFIED_LANGUAGES`.

## What the provider reported (diagnostic run, 6 Dec 2026)
Run with `python scripts/diagnose_heykoala_languages.py` (read-only GETs, key from `backend/.env`, never printed):
- **STT (Sarvam):** `saaras:v4`, `saaras:v3`, `saaras:v2.5`, `saarika:v2.5`. v4 and v3 each list `en-IN`, `kn-IN`, `hi-IN` (plus ~20 other Indian languages and `unknown`). Config fields: `model`, `language`.
- **TTS (Sarvam):** `bulbul:v4-flash`, `bulbul:v3`, `bulbul:v2`; each lists `en-IN`, `kn-IN`, `hi-IN`. Config fields: `model`, `target_language_code`, `speaker`. v4-flash has 222 catalogued voices, v3 has 37.
- **Voice catalogue quirks (found live):** the `language` filter on `/providers/tts/sarvam/voices` returns nothing for every format (even for v3), and voice objects carry only `id` and `label`. On v4-flash the language is encoded in the id as `<name>_<lang>_<style>` (e.g. `chaitra_kn_conversation`); v3 voices are plain names (e.g. `shubh`). RecoverAI therefore validates voice/language compatibility by parsing the id (v4) or by the model's language list (v3).
- **Kannada has only four `bulbul:v4-flash` voices:** `chaitra_kn_conversation`, `chaitra_kn_narration`, `chetan_kn_conversation`, `suchitra_kn_narration`.
- **`shubh` is NOT a `bulbul:v4-flash` voice.** Upgrading the models without changing voices would break TTS; the readiness check reports this as `TTS_VOICE_NOT_IN_CATALOGUE`.

### Effective configuration vs recommendation
Code defaults are unchanged from B3 (`saaras:v3`, `bulbul:v3`, speaker `shubh`) because the B3 contract and its tests assert them; the diagnostic confirms this default set is **valid for all three languages**. Sarvam recommends v4, and HeyKoala lists it, so the diagnostic also proposes (and validates against the catalogue) this upgrade:
```
HEYKOALA_STT_MODEL=saaras:v4
HEYKOALA_TTS_MODEL=bulbul:v4-flash
HEYKOALA_TTS_SPEAKER_EN_IN=ishita_en_customer
HEYKOALA_TTS_SPEAKER_KN_IN=chaitra_kn_conversation
HEYKOALA_TTS_SPEAKER_HI_IN=aarti_hi_customer
```
The voices are catalogue-valid suggestions chosen by id/style (customer/conversational), **not audition results**: a native speaker should listen before adopting them. Switch the three model/voice variables together, then re-run the diagnostic.

## Language profile architecture
`app/services/language_profiles.py` defines one typed `LanguageProfile` per language (`language_code`, `display_name`, `native_name`, `enabled`, `stt_*`, `tts_*`, `tts_speaker`, `system_prompt_language`, `validation_status`) plus conversation copy (language instructions, greetings, supplier fallback). The browser callback, the outbound callback, the readiness API and the prompts all use it. Models come from the shared `HEYKOALA_STT_*` / `HEYKOALA_TTS_*` settings; speakers from `HEYKOALA_TTS_SPEAKER_{EN_IN,KN_IN,HI_IN}` (falling back to `HEYKOALA_TTS_SPEAKER`); languages offered from `HEYKOALA_ENABLED_LANGUAGES` (default `en-IN,kn-IN`).

HeyKoala contract used (not Sarvam's REST names): `stt_config = {provider: "sarvam", config: {model, language}}`, `tts_config = {provider: "sarvam", config: {model, target_language_code, speaker}}`. All other fields in the agent configuration (system prompt, model_type, first message, LLM config, tools `[]`, VAD, call-event webhook) are unchanged. The LLM stays the configured provider (ForgeX analysis gateway is separate).

## Language selection and resolution
- **Browser:** `POST /api/voice/sessions` accepts `language_code` (`en-IN` default, `kn-IN`, `hi-IN`). It is validated against enabled, complete profiles **before anything is stored or sent to HeyKoala**, then persisted on `voice_sessions.language_code`.
- **Outbound:** `POST /api/outbound/calls` accepts the same field, stores it on `outbound_calls.language_code` (and the linked session) **before dispatch**. `/call` has no metadata, so the per-call callback reads the language from the persisted call. The request sent to HeyKoala is unchanged (no new fields).
- **Callbacks:** language is read **only from the persisted session/call**, never from callback metadata (a test sends a conflicting language and it is ignored). A row with no language (created before B7) is English. An unknown, disabled or incomplete language is **denied** (`{"allow": false}`), never silently replaced by another language.
- **Fixed per conversation.** Automatic language switching is **not implemented**: Saaras can auto-detect (`unknown`), but nothing here proves HeyKoala switches the spoken TTS language mid-call, so an "Auto" mode is not offered. The prompts tell the agent not to switch, to say politely (in the conversation language) that the call is in that language, and to hand over to the supplier's team if the person cannot continue.

## Prompts, channels and uncertain speech
- A language section is injected into the browser and outbound prompts; business rules and safety limits are identical in every language (no discounts, no extensions, no claiming payment verification, no OTP requests, no invoice changes).
- Browser prompt/greeting never claims a phone call; outbound introduces the AI as calling on behalf of the supplier and verifies the person before sharing invoice detail. Greetings exist in Kannada and Hindi for both channels. **The Kannada and Hindi wording has not been reviewed by a native speaker.**
- New "Unclear speech and confirming what you heard" section (both channels, all languages): ask to repeat rather than guess; never complete a cut-off sentence; ignore background voices/TV/noise; repeat an important blocker back and get confirmation before treating it as established; never infer a reason for non-payment from hints. This is prompt-level behaviour: it reduces, but cannot guarantee against, the model over-reading noise. No ASR confidence or language probability is invented. VAD, interruption and noise-cancellation settings were deliberately **not** changed.

## Transcripts and analysis
- Transcripts are stored as sent (Unicode, byte-exact incl. ZWNJ/ZWJ) and served as real characters. New nullable fields: `voice_transcript_entries.detected_language_code` and `language_probability` (stored only if the client supplies them from a real provider event; the current frontend does not), and the speech configuration actually served to HeyKoala is recorded on the session (`served_stt_provider`, `served_stt_model`, `served_tts_model`, `served_tts_speaker`).
- B4 (prompt version **1.1.0**): analyses in the spoken language, quotes must be exact original-script text (a translation is rejected as fabricated evidence), summaries/recommendations in English, ASR errors and background text are not treated as statements, uncertain speech => `UNDETERMINED` + human review. Evidence matching now uses Unicode NFC + whitespace only (Kannada/Hindi have canonically equivalent encodings; spelling, case and punctuation must still match). The privacy sanitiser also redacts Indic-script phone digits. The prompt-injection detector is English-only (Kannada/Hindi attempts rely on the model rules and mandatory validation). Thresholds, evidence validation and B5 policy/approval are unchanged.

## Language readiness API
`GET /api/voice/languages` returns, per language: `enabled`, `selectable`, `validation_status` (`DISABLED` / `INCOMPLETE` / `CONFIGURED` / `PROVIDER_VERIFIED` / `PROVIDER_MISMATCH` / `LIVE_VERIFIED`), models and the last provider check. It reads configuration and an in-memory cache only: **it never calls HeyKoala**. `POST /api/voice/languages/verify` (header `X-RecoverAI-Call-Token`, the server-side operator token) re-checks against the live catalogue; a failed re-check keeps the last result and reports `last_error`. A language whose check found a problem becomes unselectable. The frontend offers only `selectable` languages.

## Known limitations
- No live conversation has been verified in any language; voices were not auditioned.
- Kannada/Hindi greetings and instructions need native-speaker review.
- Outbound phone transcripts still have no automatic source (see `docs/OUTBOUND_TELEPHONY.md`), so Kannada/Hindi *phone* analysis needs transcript entries supplied by an operator.
- Whether HeyKoala's lifecycle/transcript events carry detected language or confidence is unverified, so those fields stay null.
- The English-only injection detector; no automatic language detection/switching.

## Live verification checklist (human, real credentials)
1. **Provider:** `python scripts/diagnose_heykoala_languages.py` exits 0 and shows OK for the enabled languages.
2. **English (browser):** start a session in English; confirm recognition, a natural reply, correct invoice number/amount/due date spoken, and the saved transcript text.
3. **Kannada (browser), with a Kannada speaker:** natural greeting; recognition of a Kannada question; Kannada replies; finance terms understood; invoice number and amount preserved; transcript saved in Kannada script; when you mumble or stay silent the agent asks you to repeat instead of assuming a blocker; the agent repeats an important point back for confirmation.
4. **Run B4 analysis** on the Kannada session: evidence quotes are the Kannada originals and the recommendations are in English; confirm nothing became a blocker you did not clearly state.
5. **Hindi** (only after English and Kannada pass): add `hi-IN` to `HEYKOALA_ENABLED_LANGUAGES`, repeat steps 2-4 in Hindi.
6. **Outbound:** separately authorised (see `docs/OUTBOUND_TELEPHONY.md`), consenting test number only; dispatch with `language_code` and confirm the call speaks that language (the callback loaded the right profile).
7. Only then add the language to `HEYKOALA_LIVE_VERIFIED_LANGUAGES`.

## Reliability and confirmation (B8)
The uncertainty/confirmation protocol applies in every language: the agent confirms important statements (goods not received, quantity or amount dispute, missing PO/GRN, payment claimed, payment date promised) in the conversation language before they count, treats unclear or off-topic replies as unconfirmed, and never treats background voices as the participant. The prompt gives only an English example; Kannada is generated by the model and has **not** been reviewed by a native speaker. Kannada short replies and quiet speech are the main VAD risk to test (profile `short_reply_sensitive` is an untested candidate). Hindi stays disabled. See `docs/VOICE_RELIABILITY_TEST.md`.
