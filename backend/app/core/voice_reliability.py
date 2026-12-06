"""Voice reliability configuration (B8): noise cancellation and VAD, in one place for BOTH channels.

Everything here is configuration of what RecoverAI SENDS to HeyKoala. It does not prove audio quality: the
reference values reproduce the pre-B8 behaviour exactly, and the candidate VAD profiles are UNTESTED options
for a controlled live comparison (docs/VOICE_RELIABILITY_TEST.md).

HeyKoala Silero VAD parameters (below) are NOT Sarvam Saaras realtime VAD parameters; never mix them.
"""
from pydantic import BaseModel, ConfigDict, Field, model_validator

# ---------------------------------------------------------------- noise cancellation
# Providers listed by the official HeyKoala OpenAPI (WebCallRequest / PhoneCallRequest).
NOISE_PROVIDERS = ("krisp", "krisp_viva", "hush")
# Per the spec, plain 'krisp' has no strength setting and ignores `noise_cancellation_level`.
LEVEL_PROVIDERS = ("krisp_viva", "hush")


def noise_cancellation_fields(settings) -> dict:
    """The noise-cancellation fields for a /webCall or /call request. Single source for both channels.

    Reference behaviour (unchanged): enabled, krisp_viva, level 75. A provider is never substituted: if none is
    configured the field is omitted and HeyKoala applies its own default (plain Krisp); an unavailable engine is
    handled by HeyKoala itself (the spec says the call still connects with raw audio), not by RecoverAI.
    """
    fields: dict = {"noise_cancellation": bool(settings.heykoala_noise_cancellation)}
    if not settings.heykoala_noise_cancellation:
        return fields
    provider = settings.heykoala_noise_cancellation_provider
    if provider:
        fields["noise_cancellation_provider"] = provider
    level = settings.heykoala_noise_cancellation_level
    if level is not None and provider in LEVEL_PROVIDERS:
        fields["noise_cancellation_level"] = level
    return fields


# ---------------------------------------------------------------- VAD
class VadConfig(BaseModel):
    """The ten Silero-VAD / turn-taking fields HeyKoala's configuration documents. No other keys are allowed.

    Ranges are RecoverAI sanity bounds (HeyKoala publishes none): they exist to reject typos and nonsense, not to
    define what is optimal.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    min_silence_duration: float = Field(0.55, ge=0.05, le=5.0)
    activation_threshold: float = Field(0.5, gt=0.0, lt=1.0)
    min_speech_duration: float = Field(0.05, ge=0.0, le=2.0)
    prefix_padding_duration: float = Field(0.5, ge=0.0, le=2.0)
    min_endpointing_delay: float = Field(0.3, ge=0.0, le=5.0)
    max_endpointing_delay: float = Field(1.5, ge=0.0, le=10.0)
    min_interruption_duration: float = Field(0.5, ge=0.0, le=5.0)
    min_interruption_words: int = Field(0, ge=0, le=10)
    resume_false_interruption: bool = True
    false_interruption_timeout: float = Field(0.9, ge=0.0, le=10.0)

    @model_validator(mode="after")
    def _consistent(self):
        if self.min_endpointing_delay > self.max_endpointing_delay:
            raise ValueError("min_endpointing_delay must not exceed max_endpointing_delay")
        return self


# The reference profile is the configuration used before B8 (HeyKoala guide defaults).
REFERENCE_VAD = VadConfig()

# UNTESTED candidates for a controlled A/B in live calls. Each changes few values, and each trades one failure
# mode for another (stated in the comments). None is the default and none is claimed to be better.
VAD_PROFILES: dict[str, dict] = {
    "reference": {},
    # More sensitive to quiet or short replies (quiet Kannada speech, "yes"/"no"); risk: more false activations
    # from background noise.
    "short_reply_sensitive": {"activation_threshold": 0.4, "min_silence_duration": 0.5},
    # Less sensitive to background sound and brief noises; risk: missed quiet speech and short replies, and
    # customer interruptions ignored (needs >= 1 word and a longer interruption).
    "noise_resistant": {"activation_threshold": 0.6, "min_speech_duration": 0.1,
                        "min_interruption_duration": 0.7, "min_interruption_words": 1},
    # Waits longer before deciding the customer has finished; risk: slower, less natural turn-taking.
    "patient_turn_taking": {"min_silence_duration": 0.8, "min_endpointing_delay": 0.5, "max_endpointing_delay": 2.5},
}


def resolve_vad(profile: str = "reference", overrides: dict | None = None) -> VadConfig:
    """Profile values + explicit overrides, fully validated (unknown keys, bad types and ranges raise)."""
    if profile not in VAD_PROFILES:
        raise ValueError(f"unknown VAD profile {profile!r}; choose one of {', '.join(VAD_PROFILES)}")
    merged = {**VAD_PROFILES[profile], **(overrides or {})}
    return VadConfig(**merged)


def vad_config(settings) -> dict:
    return resolve_vad(settings.heykoala_vad_profile, settings.heykoala_vad_overrides).model_dump()
