"""Transcribe the evaluation WAVs with an explicitly supplied local checkpoint."""

import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import sys
from time import perf_counter
import wave


def sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def audio_ms(path):
    with wave.open(str(path), "rb") as wav:
        if (wav.getnchannels(), wav.getframerate(), wav.getsampwidth()) != (1, 16000, 2):
            raise ValueError(f"{path.name} must be 16 kHz mono PCM16")
        frames = wav.getnframes()
        if not 0 < frames <= 20 * 16000 or len(wav.readframes(frames)) != frames * 2:
            raise ValueError(f"{path.name} must contain a complete WAV up to 20 seconds")
        return round(frames / 16, 3)


def main(model_path, clips):
    model_path = Path(model_path).resolve(strict=True)
    if not model_path.is_file():
        raise ValueError("The Whisper checkpoint must be a local file")
    paths = [Path(name) for name in clips]
    durations = [audio_ms(path) for path in paths]
    import whisper

    started = perf_counter()
    model = whisper.load_model(str(model_path), device="cpu")
    load_ms = round((perf_counter() - started) * 1000, 3)
    if not model.is_multilingual:
        raise ValueError("Use a multilingual Whisper checkpoint")
    records = []
    for path, duration in zip(paths, durations):
        started = perf_counter()
        result = model.transcribe(
            str(path), task="transcribe", fp16=False, temperature=0,
            condition_on_previous_text=False, verbose=None,
        )
        elapsed_ms = round((perf_counter() - started) * 1000, 3)
        records.append({
            "text": result["text"].strip(), "language": result["language"],
            "audioMs": duration, "elapsedMs": elapsed_ms, "sha256": sha256(path),
        })
    print(json.dumps({
        "runtime": {"openaiWhisper": version("openai-whisper"), "torch": version("torch"), "device": "cpu"},
        "modelSha256": sha256(model_path), "modelLoadMs": load_ms, "clips": records,
    }))


if __name__ == "__main__":
    try:
        main(sys.argv[1], sys.argv[2:])
    except (ModuleNotFoundError, OSError, ValueError, RuntimeError, wave.Error, EOFError) as error:
        sys.exit(str(error))
