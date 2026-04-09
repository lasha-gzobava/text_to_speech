# HW2: Individual Audio Pipeline

This script runs a full round-trip audio pipeline: text input -> TTS (two voices) -> MP3 output -> STT transcription -> accuracy comparison + cost/latency summary.

## Setup

```bash
cd /home/lasha/PycharmProjects/PythonProject/hw2
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Environment

1. Copy `.env.example` to `.env`
2. Put your OpenRouter key in `.env`

```bash
cp .env.example .env
# edit .env and set OPENROUTER_API_KEY
```

## Run

```bash
python3 hw2-audio-pipeline.py
```

Quick local check without API usage:

```bash
python3 smoke_test.py
```

Optional arguments:

```bash
python3 hw2-audio-pipeline.py --text "Your custom text here"
python3 hw2-audio-pipeline.py --audio-file audio-output/voice_nova_sample.mp3
python3 hw2-audio-pipeline.py --dry-run
```

## Expected Output (sample)

```text
=== HW2 Audio Pipeline ===

[1/4] Generating speech with voice: nova
  Text: "Machine learning models learn patterns from data, but governance is what keeps those systems aligned with people and policy."
  Generated in 2.11s
  File: /home/lasha/PycharmProjects/PythonProject/hw2/audio-output/voice_nova_sample.mp3 (47.2 KB)
  Cost: $0.0018

[2/4] Generating speech with voice: alloy
  Text: "Machine learning models learn patterns from data, but governance is what keeps those systems aligned with people and policy."
  Generated in 1.95s
  File: /home/lasha/PycharmProjects/PythonProject/hw2/audio-output/voice_alloy_sample.mp3 (46.5 KB)
  Cost: $0.0018

[3/4] Transcribing /home/lasha/PycharmProjects/PythonProject/hw2/audio-output/voice_nova_sample.mp3
  Transcript: "Machine learning models learn patterns from data, but governance is what keeps those systems aligned with people and policy."
  Transcribed in 1.53s
  Audio duration: 8.2s
  Cost: $0.0008

[4/4] Comparing original vs transcribed text
  Original:    "Machine learning models learn patterns from data, but governance is what keeps those systems aligned with people and policy."
  Transcribed: "Machine learning models learn patterns from data, but governance is what keeps those systems aligned with people and policy."
  Word overlap accuracy: 100.0%

=== API Call Logs ===
- [2026-04-09T20:35:13+00:00] TTS | model=openai/gpt-4o-mini-tts | latency=2.11s | input=122 chars | estimated_cost=$0.0018
- [2026-04-09T20:35:16+00:00] TTS | model=openai/gpt-4o-mini-tts | latency=1.95s | input=122 chars | estimated_cost=$0.0018
- [2026-04-09T20:35:18+00:00] STT | model=openai/whisper-1 | latency=1.53s | input=48311 bytes | estimated_cost=$0.0008

=== Cost and Latency Summary ===
  TTS calls:  2 | Total cost: $0.0037 | Avg latency: 2.03s
  STT calls:  1 | Total cost: $0.0008 | Avg latency: 1.53s
  Pipeline total: $0.0045

=== Pipeline complete ===
```
