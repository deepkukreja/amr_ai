"""Compare the cached assistance audio and the speaker-rate synthesis without playing audio."""

import argparse
from array import array
import hashlib
from io import BytesIO
import json
from math import sqrt
from pathlib import Path
import wave

from hands_free_bench import LocalAudio, read_wav, write_wav


def receipt_row(directory, kind):
    row, = [value for line in (directory / "audio-receipt.jsonl").read_text(encoding="utf-8").splitlines()
            if (value := json.loads(line))["kind"] == kind]
    return row


def characterize(pcm, rate):
    samples = array("h", pcm)
    active = []
    for window in range((len(samples) * 100 + rate - 1) // rate):
        start, stop = window * rate // 100, (window + 1) * rate // 100
        if max(map(abs, samples[start:stop]), default=0) >= 104:
            active.append(window)
    return {
        "sample_rate_hz": rate,
        "frames": len(samples),
        "seconds": round(len(samples) / rate, 6),
        "peak_s16": max(map(abs, samples)),
        "interior_quiet_intervals_s": [
            {"start": (a + 1) / 100, "duration": (b - a - 1) / 100}
            for a, b in zip(active, active[1:]) if b - a - 1 >= 6
        ],
        "pcm_sha256": hashlib.sha256(pcm).hexdigest(),
    }


def compare(live, cached, destination, audio):
    spoken = receipt_row(live, "assistance")
    saved = receipt_row(cached, "assistance")
    if any(spoken[key] != saved[key] for key in ("incident_id", "text", "language")):
        raise ValueError("The live and saved receipts describe different announcements")
    device = receipt_row(live, "devices")["output"]
    rate = device["rate"]
    cached_pcm, cached_rate = read_wav(cached / saved["output"]["path"])
    wav_bytes = audio.synthesize(spoken["text"], spoken["language"])
    with wave.open(BytesIO(wav_bytes), "rb") as native:
        if (native.getnchannels(), native.getsampwidth()) != (1, 2):
            raise ValueError("Expected mono PCM16 from eSpeak")
        native_pcm = native.readframes(native.getnframes())
        native_rate = native.getframerate()
    speaker_pcm = audio.convert(wav_bytes, None, rate)
    reread = audio.convert(speaker_pcm, rate, cached_rate)
    cached_again = audio.convert(wav_bytes, None, cached_rate)
    a, b = array("h", cached_pcm), array("h", reread)
    pairs = list(zip(a, b))
    dot = sum(x * y for x, y in pairs)
    norm = sqrt(sum(x * x for x, _ in pairs) * sum(y * y for _, y in pairs))
    speaker = characterize(speaker_pcm, rate)
    submitted_hash = spoken["output"].get("pcm_sha256")

    destination.mkdir(parents=True, exist_ok=False)
    write_wav(destination / "assistance-live-pcm-reference.wav", speaker_pcm, rate)
    report = {
        "incident_id": spoken["incident_id"],
        "device": device,
        "saved_pcm_matches_regenerated": cached_pcm == cached_again,
        "native_espeak": characterize(native_pcm, native_rate),
        "cached": characterize(cached_pcm, cached_rate),
        "speaker_rate_reference": speaker,
        "speaker_rate_roundtrip_correlation": dot / norm,
        "submitted_pcm_matches_reference": None if submitted_hash is None else submitted_hash == speaker["pcm_sha256"],
    }
    serialized = json.dumps(report, indent=2)
    (destination / "comparison.json").write_text(serialized + "\n", encoding="utf-8")
    print(serialized)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("live", type=Path, help="Live receipt directory")
    parser.add_argument("cached", type=Path, help="Saved bench receipt and WAV directory")
    parser.add_argument("output", type=Path, help="New directory for the reconstructed WAV and report")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--wsl-espeak-root")
    args = parser.parse_args()
    compare(args.live, args.cached, args.output, LocalAudio(args.ffmpeg, args.wsl_espeak_root))
