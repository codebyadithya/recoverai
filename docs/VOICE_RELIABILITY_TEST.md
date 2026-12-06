# Voice reliability: configuration and live test matrix (B8)

**Status:** implemented and mock-tested. **Nothing in this document is live-verified.** The configuration values below are what RecoverAI sends to HeyKoala; whether they actually improve audio or turn-taking is unknown until the matrix at the end is run with real people.

Core rule the whole milestone serves: **prefer asking the customer to repeat an unclear statement over confidently inventing what they said.** Reliability matters more than speed or apparent intelligence.

## 1. Noise cancellation
One function (`app/core/voice_reliability.py: noise_cancellation_fields`) builds the fields for **both** the browser `/webCall` request and the outbound `/call` request, so the two channels cannot drift.

| Setting | Default | Notes |
|---|---|---|
| `HEYKOALA_NOISE_CANCELLATION` | `true` | master flag |
| `HEYKOALA_NOISE_CANCELLATION_PROVIDER` | `krisp_viva` | `krisp` \| `krisp_viva` \| `hush` (the values in HeyKoala's OpenAPI). Anything else is rejected at startup. Blank = omit the field, HeyKoala then applies its own default (plain Krisp). **Never substituted by RecoverAI.** |
| `HEYKOALA_NOISE_CANCELLATION_LEVEL` | `75` | 0-100; blank = omit. Sent only for `krisp_viva` and `hush`, because the spec says plain `krisp` ignores it |

Behaviour is **unchanged from before B8** (enabled, `krisp_viva`, 75). Provider facts from the OpenAPI:
- `krisp`: background-noise suppression, included with LiveKit Cloud.
- `krisp_viva`: voice isolation, also removes competing voices (TV, people nearby); **billed extra by LiveKit**; uses a telephony-tuned model for phone callers. Whether it is provisioned for this account is unverified. Nothing in B8 enables a new paid service: if you want to avoid the charge set the provider to `krisp`.
- `hush`: self-hosted denoiser; its level is a maximum attenuation in dB (a limit, not a target) and it needs server-side `HUSH_MODE=inprocess`, which RecoverAI cannot verify.
- If the chosen engine cannot load, the spec says the call still connects with **raw audio** (no error is raised). RecoverAI cannot detect this, so a configured provider is not proof of cleaner audio.

### Browser microphone processing (frontend finding, not changed in B8)
HeyKoala's documentation advises disabling the browser's own `noiseSuppression` when server-side noise cancellation is on, because stacking both degrades audio. **The `@heykoalaai/client` SDK (0.2.x) exposes no way to configure this**: its only options are `serverUrl` (internal) and the token; its bundle only contains internal browser-compatibility shims that mention `noiseSuppression`. So the frontend currently cannot control it. Required follow-up (owner: frontend, coordinate with HeyKoala; not done here): ask HeyKoala whether the SDK already requests `noiseSuppression: false` (and what it does about echo cancellation / auto gain), and if not, whether a supported option exists. Do not work around it with undocumented SDK internals. Component involved: `frontend/src/features/voice/sessionController.ts` (`HeyKoalaCall`). Browser audio isolation is **unverified**.

## 2. VAD / turn-taking
`vad_config` in the agent-configuration callback now comes from settings and is identical for browser and outbound. These are HeyKoala's Silero-VAD fields (not Sarvam Saaras realtime VAD parameters; do not mix them).

| Field | Reference | Meaning |
|---|---|---|
| `min_silence_duration` | 0.55 | silence that ends a speech segment |
| `activation_threshold` | 0.5 | speech probability needed to start; higher = ignores more sound, risks missing quiet speech |
| `min_speech_duration` | 0.05 | shortest sound counted as speech |
| `prefix_padding_duration` | 0.5 | audio kept before detected speech (avoids cut-off first syllables) |
| `min_endpointing_delay` / `max_endpointing_delay` | 0.3 / 1.5 | how long to wait before deciding the customer has finished |
| `min_interruption_duration` | 0.5 | how long the customer must speak to interrupt the agent |
| `min_interruption_words` | 0 | words required to count as an interruption (0 = off) |
| `resume_false_interruption` / `false_interruption_timeout` | true / 0.9 | resume speaking after a false interruption, and the wait |

Configuration: `HEYKOALA_VAD_PROFILE` (default `reference`) plus optional `HEYKOALA_VAD_OVERRIDES` (a JSON object, e.g. `{"min_speech_duration":0.08}`). Validated at startup: only the ten fields above, strict types, sanity ranges (RecoverAI's own bounds; HeyKoala publishes none), and `min_endpointing_delay <= max_endpointing_delay`. An invalid value stops the app from starting rather than silently falling back.

**Reference profile = the configuration used before B8 and still the default.** Candidate profiles exist only for a controlled comparison and are **untested**; each trades one failure mode for another:
| Profile | Change | Trade-off to watch |
|---|---|---|
| `short_reply_sensitive` | threshold 0.4, silence 0.5 | catches quiet / short replies ("yes", brief Kannada); more false activation from noise |
| `noise_resistant` | threshold 0.6, min speech 0.1, interruption 0.7 s and 1 word | ignores more background sound; may miss quiet speech and customer interruptions |
| `patient_turn_taking` | silence 0.8, endpointing 0.5-2.5 | fewer cut-offs mid-thought; slower, less natural turns |

Change one profile at a time and compare against `reference` with the same speaker, line and script. **No improvement is claimed.** Do not raise `activation_threshold` without the short-reply and quiet-speech tests below.

## 3. Uncertainty and customer confirmation (agent prompts, English + Kannada; Hindi prompts share the text but Hindi stays disabled)
Both channels' prompts (`heykoala_agent.md` browser, `heykoala_outbound_agent.md` phone) now contain the same protocol:
- Four things are never confused: hearing a voice, transcribing, interpreting, and the participant confirming.
- Unclear audio: ask to repeat. Cut-off or partial: ask one focused question; never complete it. Two possible meanings: ask which. Background/competing voices or a voice that may not be the participant: do not attribute it; ask to repeat.
- **Statements that must be confirmed before they count:** goods not received; damaged goods or quantity mismatch; amount disputed; PO missing; GRN pending; payment already made; a payment date promised. The agent says its understanding back in one sentence, in the conversation language, with the invoice number exactly as given, and asks if it is correct. (The English example in the prompt is labelled as an English example; the model produces the Kannada itself. The Kannada phrasing has not been reviewed by a native speaker.)
- Only a clear yes in the participant's own words confirms. Unclear, partial, silent or off-topic replies are **not** confirmation: ask again, at most twice, then note it as unconfirmed and move on. A "no", a correction or a later contradiction keeps both versions and goes to finance review.
- A confirmation is **not** an approval, a payment or a decision. After confirming, the agent only says it will record the information for finance to review; it never implies the invoice is paid, changed, resolved or that a discount, extension or refund is agreed.

These are prompt instructions. Tests prove they are present on both channels and languages; they cannot prove a live model follows them.

## 4. B4 analysis safeguards (backend-enforced where possible)
- Prompt version is now **1.2.0**. The analysis prompt teaches: `speaker` is `"user"` (participant) or `"agent"` (the assistant, per the SDK's `Speaker` type); the assistant restating something is an interpretation, not the participant's evidence; a point is established only if the participant said it or clearly agreed after it was repeated back; contradictions are described in both versions, review is required and confidence lowered.
- **Deterministic backend rule (new):** a specific blocker whose evidence is *only* the assistant's own lines is downgraded to `UNDETERMINED` / `UNCLEAR`, confidence capped at 0.4, `MANUAL_REVIEW`, `evidence_incomplete` review trigger, with a validation note. This sits next to the existing rule for blockers with no evidence.
- Unchanged: exact-quote and speaker verification, contradiction rejection, confidence handling, backend-computed human review (the model cannot disable it), recorded payment status read from the database, B5 policy and human approval.
- No ASR or language confidence is stored or invented: HeyKoala transcript payloads are not verified to carry any, so those fields remain null.
- Not done: the backend cannot detect that the participant's words were mis-transcribed; that is why the agent confirms and finance reviews.

## 5. Channel consistency and limits
Browser and outbound receive the same language profile, noise fields and VAD profile; the tests assert it. B6 correlation, authentication, idempotency and no-redispatch behaviour are untouched. `participant_joined` is still **not** treated as proof the customer answered. Phone transcripts still have **no automatic source** (HeyKoala's `/recordings` response format is unspecified), so analysis of phone calls needs transcript entries supplied by an operator. B8 does not change that.

## 6. Manual test matrix (live, real people)
Use synthetic invoices and consenting participants. Record, for each test: what was said, what the transcript shows, how the agent responded, and any of these defects: **missed speech, false activation, false interruption, ignored interruption, cut-off first syllable, delayed response, unnatural turn-taking.** Compare profiles one change at a time; keep a note of which `HEYKOALA_VAD_PROFILE` and noise provider were active.

| Test | Setup | Pass if |
|---|---|---|
| A Clean English | quiet room, normal speech | accurate transcript, natural turns, no cut-off, correct reply |
| B Kannada | Kannada speaker | Kannada recognised and answered; transcript in Kannada script; important statements confirmed |
| C Background noise | fan or music at moderate volume | noise suppressed enough to understand; **no blocker inferred from noise**; agent asks to repeat when unclear |
| D Competing voices | a second person talking nearby | the other voice is not attributed to the customer; agent asks for repetition |
| E Short responses | "yes", "no", "okay", "repeat", a short date, brief Kannada replies, quiet speech | VAD does not systematically miss them (repeat 10x each; log misses) |
| F Confirmation | state a delivery dispute, then a payment promise | agent repeats it back and asks to confirm; an unclear reply does **not** establish it; B4 shows `UNDETERMINED` or review; B5 still needs human approval; invoice unchanged |
| G Outbound phone | **only** after B6 is live-verified, a consenting team number, per `docs/OUTBOUND_TELEPHONY.md` | same checks over PSTN; never place a call automatically |
| H Interruption | talk over the agent mid-sentence | agent stops and listens; a cough or brief noise does not stop it |
| I Pauses | pause 1 s then 4 s mid-sentence | agent does not cut in during a natural pause; replies promptly after a real end |

## 7. Remaining provider verification
- Is `krisp_viva` provisioned and billed for this account? Does an unavailable engine really fall back silently to raw audio?
- Can the browser SDK control `noiseSuppression`/echo/gain, and what does it request by default?
- Do HeyKoala transcript/lifecycle events carry per-segment confidence or detected language? (Unknown; fields stay null.)
- Are the VAD fields' accepted ranges as assumed? (HeyKoala publishes none.)
- Real-world effect of any candidate VAD profile.
