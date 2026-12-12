"""Transcribe the exact WAV archived by the Linux/Fleet verification."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from hands_free_bench import LocalVoices, read_wav


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()

    from whisper.normalizers import EnglishTextNormalizer

    receipt = json.loads((args.trial / "jetson-fleet-receipt.json").read_bytes())
    audio = receipt["speech"]["output"]
    wav = args.trial / "voice" / audio["rendered_wav"]
    wav_sha256 = sha256(wav.read_bytes()).hexdigest()
    if wav_sha256 != audio["wav_sha256"]:
        raise ValueError("The input WAV does not match the tunnel and ALSA receipt")

    decoder = LocalVoices(args.checkpoint, args.ffmpeg, None, None)
    pcm, rate = read_wav(wav)
    transcription = decoder.decode(pcm, rate, greeting=False, language="en")
    normalize = EnglishTextNormalizer()
    receipt["file_loopback"] = {
        "transcription": transcription, "wav_sha256": wav_sha256, "checkpoint_sha256": decoder.model_sha256,
        "normalized_match": normalize(transcription["text"]) == normalize(receipt["incident"]["text"]),
        "duration_s": len(pcm) / (2 * rate), "source": "Exact ALSA submission WAV",
    }
    report = json.dumps(receipt, indent=2) + "\n"
    with (args.trial / "jetson-fleet-verified.json").open("x", encoding="utf-8") as output:
        output.write(report)
    print(report)


if __name__ == "__main__":
    main()
