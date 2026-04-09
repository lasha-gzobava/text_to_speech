# Data Governance Reflection (HW2)

## 1) Consent

If this pipeline processed real user voice instead of synthetic TTS output, consent would need to be explicit, informed, and revocable. In my current run, I generated `audio-output/voice_nova_sample.mp3` and `audio-output/voice_alloy_sample.mp3` from text and then transcribed `audio-output/voice_nova_sample.mp3`. For real users, I would show a consent screen *before recording starts*, not after upload. The screen would say:

- what is collected (raw audio + transcript text),
- why it is collected (speech synthesis/transcription features),
- which processor is used (OpenRouter + model providers),
- expected retention period,
- and a clear opt-in checkbox: "I agree to audio processing for this session."

I would include separate toggles for (a) core processing and (b) optional model-improvement analytics. Consent should be recorded with timestamp and policy version, for example: `2026-04-09T18:10:13Z`, matching the style used in my API logs. Revocation should be available in account settings and also inside the session UI. After revocation, new recordings must stop immediately, and previously retained files should be queued for deletion unless legal requirements require otherwise. A "Delete my audio now" action should remove both `audio-output/*.mp3` files and associated transcript records.

## 2) Retention

Retention should match risk and business need, not a one-size policy.

- **(a) Study app generating lessons:** keep generated lesson audio short-term (for example 30 days) so users can replay content, then auto-delete if inactive. My sample files are tiny (10 bytes each in dry-run; real runs are larger), but volume still grows over time.
- **(b) Customer service transcription:** keep transcripts longer than raw audio. Example policy: raw audio 30-90 days for dispute handling, transcripts 1 year for quality analytics, then anonymize or purge.
- **(c) Medical intake form:** strongest controls. Keep only the minimum needed under healthcare regulation and institutional policy. Encrypt at rest, strict access logs, and role-based access. Raw audio might be deleted quickly after verified transcription, while official records follow legal retention schedules.

In all three cases, retention clocks should be automated and auditable.

## 3) PII in Audio

Audio carries risks beyond transcript words. Voice itself can be biometric identity data, so even if text is anonymized, a speaker may still be identifiable. Accent and language markers can reveal ethnicity or region. Background sounds can expose location (school bell, hospital monitor, TV station), other people, or private events. Emotional state (stress, panic, fatigue) can be inferred from tone and cadence, even when the literal text is neutral. File metadata (timestamps, device identifiers, original filenames) can leak additional context. In my pipeline, logs include timestamps and file paths; in production, those logs should avoid unnecessary personal identifiers and should be access-controlled.

## 4) Capstone Application

For our capstone, **Graphite** is a semantic code intelligence platform that processes repository source code, service metadata, topology links, and documentation artifacts. It does not process human speech or user-recorded audio in the current scope. That means our present governance focus is mainly on code/privacy boundaries (for example GitHub OAuth tokens, repository access permissions, and storage of generated summaries), not voice-specific risks like biometric identity, emotional inference, or background-sound leakage. In short, because we are currently non-audio, we do not need audio consent prompts or audio retention workflows in the release baseline.

If we add audio later (for example voice notes, narrated architecture summaries, or voice-based query input), the controls from this reflection become mandatory at launch. We would need explicit opt-in consent before recording, clear disclosure of processors/providers, and a revocation + deletion flow that removes both raw audio and derived transcripts. We would also need tighter retention classes by use case (short retention for convenience features, longer only when justified), encryption at rest/in transit, restricted access logs, and metadata minimization so timestamps/device details are not over-collected. Finally, we would treat audio-derived data as higher-risk than plain text and run periodic governance reviews to confirm that collection remains necessary and proportionate.
