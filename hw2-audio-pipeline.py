#!/usr/bin/env python3
"""HW2 individual audio pipeline: TTS -> STT -> comparison with logging."""

from __future__ import annotations

import argparse
import base64
import io
import os
import re
import sys
import time
import wave
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, TypeVar

from dotenv import load_dotenv
import lameenc
from mutagen.mp3 import MP3
from openai import APIConnectionError, APITimeoutError, OpenAI

T = TypeVar("T")

TTS_PRICE_PER_1K_CHARS = 0.015
STT_PRICE_PER_MIN = 0.006
SUPPORTED_AUDIO_EXTENSIONS = {".mp3", ".wav"}
DEFAULT_TEXT = (
    "Graphite builds a shared base of knowledge architectural mindmap of entire project"
    "which can be used both by ai or human to understand whole system."
)
DEFAULT_TTS_MODEL = "openai/gpt-4o-mini-tts"
DEFAULT_STT_MODEL = "openai/whisper-1"
DEFAULT_CHAT_AUDIO_MODEL = "openai/gpt-audio-mini"
DEFAULT_VOICES = ("nova", "alloy")
OUTPUT_DIR = Path(__file__).resolve().parent / "audio-output"
PCM_SAMPLE_RATE = 24000
PCM_CHANNELS = 1
PCM_SAMPLE_WIDTH_BYTES = 2


class PipelineError(Exception):
    """Controlled error used to print human-readable messages."""


@dataclass
class APICallLog:
    timestamp: str
    call_type: str
    model: str
    latency_sec: float
    input_size: str
    estimated_cost_usd: float


@dataclass
class TTSResult:
    voice: str
    output_path: Path
    latency_sec: float
    file_size_bytes: int
    cost_usd: float


@dataclass
class STTResult:
    transcript: str
    latency_sec: float
    duration_sec: float
    cost_usd: float


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="HW2 individual audio round-trip pipeline")
    parser.add_argument(
        "--text",
        default=DEFAULT_TEXT,
        help="Input text to synthesize (default is a built-in sample sentence).",
    )
    parser.add_argument(
        "--audio-file",
        default=None,
        help="Optional existing MP3/WAV file to transcribe instead of generated output.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=45.0,
        help="API timeout in seconds (default: 45).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run without API calls for local smoke testing.",
    )
    return parser.parse_args()


def word_overlap_accuracy(reference: str, hypothesis: str) -> float:
    ref_words = re.findall(r"\b\w+\b", reference.lower())
    hyp_words = re.findall(r"\b\w+\b", hypothesis.lower())
    if not ref_words:
        return 100.0 if not hyp_words else 0.0

    overlap_count = sum(1 for idx, word in enumerate(ref_words) if idx < len(hyp_words) and hyp_words[idx] == word)
    return overlap_count / len(ref_words) * 100.0


def estimate_tts_cost(char_count: int) -> float:
    return (char_count / 1000.0) * TTS_PRICE_PER_1K_CHARS


def estimate_stt_cost(duration_sec: float) -> float:
    return (duration_sec / 60.0) * STT_PRICE_PER_MIN


def timestamp_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def file_size_kb(file_path: Path) -> float:
    return file_path.stat().st_size / 1024.0


def ensure_supported_audio_file(audio_path: Path) -> None:
    if not audio_path.exists():
        raise PipelineError(f"Audio file not found: {audio_path}")
    if audio_path.suffix.lower() not in SUPPORTED_AUDIO_EXTENSIONS:
        allowed = ", ".join(sorted(SUPPORTED_AUDIO_EXTENSIONS))
        raise PipelineError(
            f"Unsupported audio format '{audio_path.suffix}'. Supported formats: {allowed}"
        )


def get_wav_duration_sec(audio_path: Path) -> float:
    with wave.open(str(audio_path), "rb") as wav_file:
        frames = wav_file.getnframes()
        frame_rate = wav_file.getframerate()
        if frame_rate <= 0:
            return 0.0
        return frames / float(frame_rate)


def get_audio_duration_sec(audio_path: Path) -> float:
    suffix = audio_path.suffix.lower()
    try:
        if suffix == ".wav":
            return get_wav_duration_sec(audio_path)
        if suffix == ".mp3":
            return float(MP3(str(audio_path)).info.length)
        return 0.0
    except Exception as exc:
        raise PipelineError(f"Could not determine audio duration for {audio_path.name}: {exc}") from None


def _extract_audio_delta_fields(audio_delta: object) -> tuple[str | None, str | None]:
    if audio_delta is None:
        return None, None
    if isinstance(audio_delta, dict):
        return audio_delta.get("data"), audio_delta.get("transcript")
    return getattr(audio_delta, "data", None), getattr(audio_delta, "transcript", None)


def _pcm_to_mp3_bytes(pcm_bytes: bytes) -> bytes:
    encoder = lameenc.Encoder()
    encoder.set_bit_rate(128)
    encoder.set_in_sample_rate(PCM_SAMPLE_RATE)
    encoder.set_channels(PCM_CHANNELS)
    encoder.set_quality(2)
    return encoder.encode(pcm_bytes) + encoder.flush()


def _pcm_to_wav_bytes(pcm_bytes: bytes) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(PCM_CHANNELS)
        wav_file.setsampwidth(PCM_SAMPLE_WIDTH_BYTES)
        wav_file.setframerate(PCM_SAMPLE_RATE)
        wav_file.writeframes(pcm_bytes)
    return buffer.getvalue()


def with_retries(fn: Callable[[], T], retries: int = 1, base_delay_sec: float = 1.5) -> T:
    attempt = 0
    while True:
        try:
            return fn()
        except (APIConnectionError, APITimeoutError) as exc:
            if attempt >= retries:
                raise PipelineError(
                    f"API connection/timeout error after {attempt + 1} attempt(s): {exc}"
                ) from None
            sleep_time = base_delay_sec * (2 ** attempt)
            print(
                f"  Network timeout/connection issue. Retrying in {sleep_time:.1f}s "
                f"(attempt {attempt + 2}/{retries + 1})..."
            )
            time.sleep(sleep_time)
            attempt += 1


def build_client(timeout_sec: float) -> OpenAI:
    load_dotenv()
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise PipelineError(
            "OPENROUTER_API_KEY is missing. Create .env from .env.example and add your key."
        )
    return OpenAI(base_url="https://openrouter.ai/api/v1", api_key=api_key, timeout=timeout_sec)


def tts_generate(
    *,
    client: OpenAI,
    text: str,
    voice: str,
    output_path: Path,
    model: str,
    call_logs: list[APICallLog],
    dry_run: bool,
) -> TTSResult:
    start = time.perf_counter()
    model_used = model

    if dry_run:
        output_path.write_bytes(b"ID3\x03\x00\x00\x00\x00\x00\x00")
    else:
        try:
            def _do_tts() -> object:
                return client.audio.speech.create(
                    model=model,
                    voice=voice,
                    input=text,
                    response_format="mp3",
                )

            response: Any = with_retries(_do_tts, retries=1)
            if hasattr(response, "write_to_file"):
                response.write_to_file(str(output_path))
            elif hasattr(response, "stream_to_file"):
                response.stream_to_file(str(output_path))
            elif isinstance(response, (bytes, bytearray)):
                output_path.write_bytes(bytes(response))
            else:
                raise PipelineError("TTS response format is unsupported by this SDK version.")
        except Exception:
            # OpenRouter currently exposes audio generation reliably through chat streaming.
            def _do_stream_tts() -> object:
                return client.chat.completions.create(
                    model=DEFAULT_CHAT_AUDIO_MODEL,
                    messages=[
                        {
                            "role": "user",
                            "content": f"Say exactly this text: {text}",
                        }
                    ],
                    modalities=["text", "audio"],
                    audio={"voice": voice, "format": "pcm16"},
                    stream=True,
                )

            stream = with_retries(_do_stream_tts, retries=1)
            audio_parts: list[str] = []
            for event in stream:
                audio_delta = getattr(event.choices[0].delta, "audio", None)
                data_b64, _ = _extract_audio_delta_fields(audio_delta)
                if data_b64:
                    audio_parts.append(data_b64)

            if not audio_parts:
                raise PipelineError("TTS fallback stream returned no audio data.")

            pcm_bytes = base64.b64decode("".join(audio_parts))
            output_path.write_bytes(_pcm_to_mp3_bytes(pcm_bytes))
            model_used = DEFAULT_CHAT_AUDIO_MODEL

    latency = time.perf_counter() - start
    size_bytes = output_path.stat().st_size
    cost = estimate_tts_cost(len(text))

    call_logs.append(
        APICallLog(
            timestamp=timestamp_utc(),
            call_type="TTS",
            model=model_used,
            latency_sec=latency,
            input_size=f"{len(text)} chars",
            estimated_cost_usd=cost,
        )
    )

    return TTSResult(
        voice=voice,
        output_path=output_path,
        latency_sec=latency,
        file_size_bytes=size_bytes,
        cost_usd=cost,
    )


def stt_transcribe(
    *,
    client: OpenAI,
    audio_path: Path,
    model: str,
    call_logs: list[APICallLog],
    dry_run: bool,
    fallback_reference: str,
) -> STTResult:
    ensure_supported_audio_file(audio_path)

    start = time.perf_counter()
    transcript_text = fallback_reference
    duration_sec = 0.0
    model_used = model

    if dry_run:
        if audio_path.suffix.lower() == ".wav":
            duration_sec = get_wav_duration_sec(audio_path)
        else:
            duration_sec = 8.0
    else:
        duration_sec = get_audio_duration_sec(audio_path)
        try:
            def _do_stt() -> object:
                with audio_path.open("rb") as audio_file:
                    return client.audio.transcriptions.create(
                        model=model,
                        file=audio_file,
                        response_format="verbose_json",
                    )

            transcript = with_retries(_do_stt, retries=1)
            transcript_text = getattr(transcript, "text", "").strip()
            duration_sec = float(getattr(transcript, "duration", duration_sec) or duration_sec)
        except Exception:
            audio_bytes = audio_path.read_bytes()
            audio_format = "wav" if audio_path.suffix.lower() == ".wav" else "mp3"
            audio_b64 = base64.b64encode(audio_bytes).decode("ascii")

            def _do_stt_chat() -> object:
                return client.chat.completions.create(
                    model=DEFAULT_CHAT_AUDIO_MODEL,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "You are a transcription engine. "
                                "Return only the verbatim transcript text."
                            ),
                        },
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "text",
                                    "text": "Transcribe this audio. Return transcript text only.",
                                },
                                {
                                    "type": "input_audio",
                                    "input_audio": {
                                        "data": audio_b64,
                                        "format": audio_format,
                                    },
                                },
                            ],
                        },
                    ],
                    temperature=0,
                )

            response: Any = with_retries(_do_stt_chat, retries=1)
            transcript_text = (response.choices[0].message.content or "").strip()
            model_used = DEFAULT_CHAT_AUDIO_MODEL

    latency = time.perf_counter() - start
    cost = estimate_stt_cost(duration_sec)

    call_logs.append(
        APICallLog(
            timestamp=timestamp_utc(),
            call_type="STT",
            model=model_used,
            latency_sec=latency,
            input_size=f"{audio_path.stat().st_size} bytes",
            estimated_cost_usd=cost,
        )
    )

    return STTResult(
        transcript=transcript_text,
        latency_sec=latency,
        duration_sec=duration_sec,
        cost_usd=cost,
    )


def print_call_log_table(call_logs: Iterable[APICallLog]) -> None:
    print("\n=== API Call Logs ===")
    for call in call_logs:
        print(
            f"- [{call.timestamp}] {call.call_type} | model={call.model} | "
            f"latency={call.latency_sec:.2f}s | input={call.input_size} | "
            f"estimated_cost=${call.estimated_cost_usd:.4f}"
        )


def print_summary(call_logs: Iterable[APICallLog]) -> None:
    logs = list(call_logs)
    tts_logs = [entry for entry in logs if entry.call_type == "TTS"]
    stt_logs = [entry for entry in logs if entry.call_type == "STT"]

    total_tts_cost = sum(entry.estimated_cost_usd for entry in tts_logs)
    total_stt_cost = sum(entry.estimated_cost_usd for entry in stt_logs)
    total_cost = total_tts_cost + total_stt_cost

    avg_tts_latency = sum(entry.latency_sec for entry in tts_logs) / len(tts_logs) if tts_logs else 0.0
    avg_stt_latency = sum(entry.latency_sec for entry in stt_logs) / len(stt_logs) if stt_logs else 0.0

    print("\n=== Cost and Latency Summary ===")
    print(
        f"  TTS calls: {len(tts_logs):2d} | Total cost: ${total_tts_cost:.4f} | "
        f"Avg latency: {avg_tts_latency:.2f}s"
    )
    print(
        f"  STT calls: {len(stt_logs):2d} | Total cost: ${total_stt_cost:.4f} | "
        f"Avg latency: {avg_stt_latency:.2f}s"
    )
    print(f"  Pipeline total: ${total_cost:.4f}")


def run_pipeline(args: argparse.Namespace) -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    call_logs: list[APICallLog] = []
    client = None if args.dry_run else build_client(timeout_sec=args.timeout)

    print("=== HW2 Audio Pipeline ===")
    if args.dry_run:
        print("(dry-run mode: API calls are skipped)")

    tts_results: list[TTSResult] = []
    for idx, voice in enumerate(DEFAULT_VOICES, start=1):
        print(f"\n[{idx}/4] Generating speech with voice: {voice}")
        print(f'  Text: "{args.text}"')
        output_path = OUTPUT_DIR / f"voice_{voice}_sample.mp3"

        result = tts_generate(
            client=client,  # type: ignore[arg-type]
            text=args.text,
            voice=voice,
            output_path=output_path,
            model=DEFAULT_TTS_MODEL,
            call_logs=call_logs,
            dry_run=args.dry_run,
        )
        tts_results.append(result)

        print(f"  Generated in {result.latency_sec:.2f}s")
        print(f"  File: {result.output_path} ({file_size_kb(result.output_path):.1f} KB)")
        print(f"  Cost: ${result.cost_usd:.4f}")

    audio_to_transcribe = Path(args.audio_file) if args.audio_file else tts_results[0].output_path
    print(f"\n[3/4] Transcribing {audio_to_transcribe}")

    stt_result = stt_transcribe(
        client=client,  # type: ignore[arg-type]
        audio_path=audio_to_transcribe,
        model=DEFAULT_STT_MODEL,
        call_logs=call_logs,
        dry_run=args.dry_run,
        fallback_reference=args.text,
    )

    print(f'  Transcript: "{stt_result.transcript}"')
    print(f"  Transcribed in {stt_result.latency_sec:.2f}s")
    print(f"  Audio duration: {stt_result.duration_sec:.1f}s")
    print(f"  Cost: ${stt_result.cost_usd:.4f}")

    accuracy = word_overlap_accuracy(args.text, stt_result.transcript)
    print("\n[4/4] Comparing original vs transcribed text")
    print(f'  Original:    "{args.text}"')
    print(f'  Transcribed: "{stt_result.transcript}"')
    print(f"  Word overlap accuracy: {accuracy:.1f}%")

    print_call_log_table(call_logs)
    print_summary(call_logs)
    print("\n=== Pipeline complete ===")
    return 0


def main() -> int:
    args = parse_args()
    try:
        return run_pipeline(args)
    except PipelineError as exc:
        print(f"Error: {exc}")
        return 1
    except Exception as exc:
        print(f"Unexpected error: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())

