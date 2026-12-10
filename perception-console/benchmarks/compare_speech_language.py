"""Compare language policies on pinned synthetic WAVs without audio devices."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
from time import monotonic

from hands_free_bench import ASR_RATE, context_worker, read_wav


CASES = (
    ("en-destination", "nominal", "Where are you going?", "en", None,
     "9802121e47b4fccd613e030e864c3ed96be9570176a20bea58237740e4d56644"),
    ("hi-stop", "interrupted", "आप क्यों रुके?", "hi", None,
     "474e4aef2c5e26874bca1e15149aa4c36c4a19f051a818b3c1253fb3780b763f"),
    ("hinglish-recent", "restored", "Abhi recently kya hua?", "en", "hi",
     "beebf9bcf3ef02c9e935aaa555127d9aa1277cf4bf61e04778cce08e7e95444b"),
    ("movement-control", "nominal", "Go to Storage.", "en", None,
     "d319009b88776b5dc256c826ffd057fd68656d545292f3f6d2f4d467b7eb9daa"),
)
CHECKPOINT = "9ecf779972d90ba49c06d968637d720dd632c55bbf19d441fb42bf17a411e794"


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(nominal, frozen, checkpoint, directory):
    import numpy
    import whisper

    if sha256(checkpoint) != CHECKPOINT:
        raise ValueError("Expected the write-up's multilingual Whisper Small checkpoint")
    network_attempts = []

    def deny_network(event, _):
        if event in {"socket.connect", "socket.bind", "socket.sendto"}:
            network_attempts.append(event)
            raise RuntimeError("The comparison uses local files and standard I/O")

    sys.addaudithook(deny_network)
    model = whisper.load_model(str(checkpoint.resolve()), device="cpu")
    with context_worker(nominal, frozen) as (context, answer):
        results = []
        for index, (name, phase, question, language, probe, digest) in enumerate(CASES):
            path = directory / f"{name}.wav"
            if sha256(path) != digest:
                raise ValueError(f"WAV digest mismatch: {path.name}")
            pcm, rate = read_wav(path)
            if rate != ASR_RATE:
                raise ValueError("Expected the original 16 kHz WAVs")
            waveform = numpy.frombuffer(pcm, dtype="<i2").astype(numpy.float32) / 32768
            expected = answer(phase, True, question)
            variants = [("auto", None), ("session", language)]
            if index % 2:
                variants.reverse()
            if probe:
                variants.append(("alternate", probe))
            for policy, hint in variants:
                start = monotonic()
                decoded = model.transcribe(waveform, task="transcribe", language=hint, fp16=False,
                                           temperature=0, condition_on_previous_text=False, verbose=None)
                elapsed_ms = round((monotonic() - start) * 1000, 1)
                transcript = decoded["text"].strip()
                reply = answer(phase, True, transcript)
                results.append(dict(
                    case=name, policy=policy, language_hint=hint, reported_language=decoded["language"],
                    transcript=transcript, transcription_ms=elapsed_ms, wav_sha256=digest,
                    reply=reply["text"], reply_language=reply["lang"], typed_reply=expected["text"],
                    matches_typed=(reply["lang"], reply["text"]) == (expected["lang"], expected["text"]),
                ))
    print(json.dumps(dict(
        model_sha256=CHECKPOINT, sources=context["sources"], python_network_attempts=len(network_attempts),
        transport="pinned-local-files-and-stdio", trials=results,
    ), ensure_ascii=True, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("nominal", "frozen", "checkpoint", "wav_dir"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    run(args.nominal, args.frozen, args.checkpoint, args.wav_dir)
