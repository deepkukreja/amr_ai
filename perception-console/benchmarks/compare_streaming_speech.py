"""Pace saved English fixtures through two CPU recognizers and the replay conversation."""

import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
import sys
from time import perf_counter, sleep

import numpy as np
import sherpa_onnx

from hands_free_bench import (
    ASR_RATE, FRAME_MS, GREETING, REPEAT, WINDOWS_OUTPUT_RATE, Conversation, LocalVoices,
    Segmenter, context_worker, read_wav, rms, write_wav,
)


THREADS = 4
THRESHOLD = 100
BLOCK_BYTES = ASR_RATE * FRAME_MS // 1000 * 2
ZIP_FILES = {
    "tokens": "tokens.txt",
    "encoder": "encoder-epoch-99-avg-1.int8.onnx",
    "decoder": "decoder-epoch-99-avg-1.onnx",
    "joiner": "joiner-epoch-99-avg-1.int8.onnx",
}
VOICES = {1: "expr-voice-2-f", 4: "expr-voice-4-m"}
SPEED = 0.92


def file_sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def ms(seconds):
    return round(1000 * seconds, 3)


def blocks(pcm):
    # Retain original trailing audio and add the same room-tone-free padding for each runtime.
    padded = bytes(BLOCK_BYTES * 20) + pcm
    padded += bytes((-len(padded) % BLOCK_BYTES) + BLOCK_BYTES * 75)
    return [padded[i:i + BLOCK_BYTES] for i in range(0, len(padded), BLOCK_BYTES)]


def pace(pcm, whisper, zipformer, greeting, language):
    frames = blocks(pcm)
    last_voiced_index = max(i for i, frame in enumerate(frames, 1) if rms(frame) >= THRESHOLD)
    capture = Segmenter(ASR_RATE, THRESHOLD, preroll_ms=100 if greeting else 400)
    candidate = zipformer.create_stream() if zipformer else None
    compute = 0.0
    reason = "end-of-file"
    started = perf_counter()
    for index, frame in enumerate(frames, 1):
        sleep(max(0, started + index * FRAME_MS / 1000 - perf_counter()))
        if candidate is None:
            clip = capture.push(frame)
            if clip is not None:
                reason = capture.last_capture["end_reason"]
                break
        else:
            decode_started = perf_counter()
            samples = np.frombuffer(frame, dtype="<i2").astype(np.float32) / 32768
            candidate.accept_waveform(ASR_RATE, samples)
            while zipformer.is_ready(candidate):
                zipformer.decode_stream(candidate)
            endpoint = zipformer.is_endpoint(candidate)
            compute += perf_counter() - decode_started
            if endpoint:
                reason = "zipformer-endpoint"
                break
    endpoint_time = perf_counter()
    if candidate is None:
        if clip is None:
            raise ValueError("Voiced benchmark fixture did not finalize through the bench segmenter")
        decoded = whisper.decode(clip, ASR_RATE, greeting, language)
        compute = decoded["transcription_ms"] / 1000
    else:
        decode_started = perf_counter()
        if reason == "end-of-file":
            candidate.input_finished()
            while zipformer.is_ready(candidate):
                zipformer.decode_stream(candidate)
        decoded = dict(text=zipformer.get_result(candidate).strip(), language="en", language_mode="fixed-en")
        compute += perf_counter() - decode_started
    finalized = perf_counter()
    last_voiced_time = started + last_voiced_index * FRAME_MS / 1000
    timing = dict(
        endpoint=reason, frames_fed=index, last_voiced_input_ms=last_voiced_index * FRAME_MS,
        stopped_before_last_voiced=index < last_voiced_index,
        last_voiced_to_endpoint_ms=ms(endpoint_time - last_voiced_time),
        endpoint_to_transcript_ms=ms(finalized - endpoint_time),
        decoder_compute_ms=ms(compute),
    )
    return decoded, timing, last_voiced_time


def make_cache(args, audio, texts):
    model = args.kitten
    config = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
        kitten=sherpa_onnx.OfflineTtsKittenModelConfig(
            model=str(model / "model.fp16.onnx"), voices=str(model / "voices.bin"),
            tokens=str(model / "tokens.txt"), data_dir=str(model / "espeak-ng-data"),
        ), num_threads=THREADS, provider="cpu",
    ))
    if not config.validate():
        raise ValueError("Invalid Kitten Nano voice package")
    tts = sherpa_onnx.OfflineTts(config)
    cache, previews = {}, []
    for sid, voice in VOICES.items():
        phrases = texts.items() if sid == 1 else [(name, texts[name]) for name in ("destination", "assistance")]
        for name, text in phrases:
            onset = perf_counter()
            rendered = tts.generate(text=text, sid=sid, speed=SPEED)
            pcm24 = (np.clip(rendered.samples, -1, 32767 / 32768) * 32768).astype("<i2").tobytes()
            pcm = audio.convert(pcm24, rendered.sample_rate, WINDOWS_OUTPUT_RATE)
            if rms(pcm) <= 50:
                raise ValueError(f"Voice {voice} generated no useful PCM for {name}")
            row = dict(voice=voice, speaker_id=sid, phrase=name, text=text, rate=WINDOWS_OUTPUT_RATE,
                       frames=len(pcm) // 2, render_and_resample_ms=ms(perf_counter() - onset),
                       pcm_sha256=hashlib.sha256(pcm).hexdigest())
            if name in ("destination", "assistance"):
                path = args.output / f"{voice}-{name}.wav"
                write_wav(path, pcm, WINDOWS_OUTPUT_RATE)
                row.update(wav=path.name, wav_sha256=file_sha256(path))
            previews.append(row)
            if sid == 1:
                cache[text] = pcm
    return cache, previews


def run_engine(whisper, zipformer, context, answer, cache, fixtures, texts):
    elapsed = 0.0
    timing, raw = {}, None
    last_voiced = None
    spoken, operator = [], []

    def decode(pcm, _, greeting, language):
        nonlocal timing, raw, last_voiced
        raw, timing, last_voiced = pace(pcm, whisper, zipformer, greeting, language)
        return raw

    def record_intent(phase, fresh, transcript):
        start = perf_counter()
        result = answer(phase, fresh, transcript)
        timing["resolver_ms"] = ms(perf_counter() - start)
        return result

    def cache_only_speaker(text, lang, kind):
        ready_to_render = perf_counter()
        pcm = cache.get(text)
        timing.update(pcm_cache_hit=pcm is not None, cache_lookup_ms=ms(perf_counter() - ready_to_render))
        if last_voiced is not None:
            timing["last_voiced_to_final_intent_ms"] = ms(ready_to_render - last_voiced)
            if pcm is not None:
                timing["last_voiced_to_pcm_ready_ms"] = ms(perf_counter() - last_voiced)
        spoken.append(dict(kind=kind, text=text, language=lang))
        return {"sink": "pcm-cache", "hit": pcm is not None}

    bench = Conversation(decode, record_intent, cache_only_speaker, operator.append,
                         lambda row: None, lambda: elapsed, english_follow_up=True)
    results = []

    def hear(name, pcm, expected, expected_text=None, **state):
        nonlocal elapsed, timing, raw, last_voiced
        elapsed += 1
        raw, timing, last_voiced = None, {}, None
        first = len(spoken)
        disposition = bench.hear(pcm, ASR_RATE, **state)
        emitted = spoken[first:]
        result = dict(case=name, disposition=disposition, expected=expected, recognized=raw,
                      output=emitted, matches_expected=(disposition == expected and
                      [part["text"] for part in emitted] == ([expected_text] if expected_text else [])), **timing)
        results.append(result)
        print(json.dumps(dict(engine="zipformer" if zipformer else "whisper", **result), ensure_ascii=True), flush=True)

    hear("silence", fixtures["silence"], "silence")
    hear("room-noise", fixtures["room-noise"], "silence")
    hear("ambient", fixtures["bystander"], "background")
    hear("idle-destination", fixtures["en-destination"], "background")
    for case, clip, target, fresh in (
        ("destination", "en-destination", "destination", True),
        ("stale-destination", "en-destination", "stale", False),
        ("fragment", "fragment", "guidance", True),
        ("movement", "movement-control", "guidance", True),
    ):
        hear(f"hello-before-{case}", fixtures["hello"], "greeting", texts["hello"])
        if case == "destination":
            hear("self-playback", fixtures["self-playback"], "playback", origin="speaker")
        hear(case, fixtures[clip], "reply", texts[target], fresh=fresh)
    timing, last_voiced = {}, None
    before = len(spoken)
    event = context["assistance"]
    deliveries = [bench.incident(event, mode) for mode in ("historical", "simulated-live", "simulated-live")]
    assert deliveries == [False, True, False] and len(spoken) - before == len(operator) == 1
    assert operator[0]["incident_id"] == event["incident_id"] and spoken[-1]["text"] == event["text"]
    return dict(cases=results, assistance=dict(deliveries=deliveries, announcement=spoken[-1],
                operator_event=operator[0], pcm_cache_hit=timing["pcm_cache_hit"]), motion_requests=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("nominal", "frozen", "whisper", "zipformer", "kitten", "fixtures", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--all-int8", action="store_true", help="Use the archive's optional INT8 decoder as well.")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    zip_files = dict(ZIP_FILES)
    if args.all_int8:
        zip_files["decoder"] = "decoder-epoch-99-avg-1.int8.onnx"
    network_attempts = []

    def deny_network(event, _):
        if event in {"socket.connect", "socket.bind", "socket.sendto"}:
            network_attempts.append(event)
            raise RuntimeError("The streaming benchmark uses local inputs only")

    sys.addaudithook(deny_network)
    start = perf_counter()
    whisper = LocalVoices(args.whisper, args.ffmpeg, None, None)
    whisper_load = ms(perf_counter() - start)
    start = perf_counter()
    zipformer = sherpa_onnx.OnlineRecognizer.from_transducer(
        **{role: str(args.zipformer / name) for role, name in zip_files.items()},
        sample_rate=ASR_RATE, feature_dim=80, num_threads=THREADS, provider="cpu",
        enable_endpoint_detection=True, rule1_min_trailing_silence=1.2,
        rule2_min_trailing_silence=0.48, rule3_min_utterance_length=8.0, decoding_method="greedy_search",
    )
    zipformer_load = ms(perf_counter() - start)
    fixture_names = ("hello", "en-destination", "movement-control", "bystander", "silence", "room-noise")
    fixtures, hashes = {}, {}
    for name in fixture_names:
        path = args.fixtures / f"{name}.wav"
        pcm, rate = read_wav(path)
        if rate != ASR_RATE:
            raise ValueError(f"{path.name} must be 16 kHz")
        fixtures[name], hashes[name] = pcm, file_sha256(path)
    fixtures["fragment"] = fixtures["en-destination"][ASR_RATE * 2 * 620 // 1000:]
    hashes["fragment_pcm"] = hashlib.sha256(fixtures["fragment"]).hexdigest()

    with context_worker(args.nominal, args.frozen) as (context, answer):
        texts = dict(hello=GREETING["hello"][1], repeat=REPEAT["en"],
                     destination=answer("nominal", True, "Where are you going?")["text"],
                     stale=answer("nominal", False, "Where are you going?")["text"],
                     guidance=answer("nominal", True, "Go to storage.")["text"],
                     assistance=context["assistance"]["text"])
        cache, previews = make_cache(args, whisper.audio, texts)
        fixtures["self-playback"] = whisper.audio.convert(cache[texts["hello"]], WINDOWS_OUTPUT_RATE, ASR_RATE)
        hashes["self_playback_pcm"] = hashlib.sha256(fixtures["self-playback"]).hexdigest()
        engines = {
            "whisper-small": run_engine(whisper, None, context, answer, cache, fixtures, texts),
            "zipformer-int8": run_engine(whisper, zipformer, context, answer, cache, fixtures, texts),
        }
    zip_models = {name: {"sha256": file_sha256(args.zipformer / name), "bytes": (args.zipformer / name).stat().st_size}
                  for name in zip_files.values()}
    kitten_models = {name: file_sha256(args.kitten / name) for name in ("model.fp16.onnx", "voices.bin", "tokens.txt")}
    receipt = dict(host=platform.platform(), python=platform.python_version(), threads=THREADS,
                   sherpa_onnx=version("sherpa-onnx"), source_records=context["sources"], fixture_sha256=hashes,
                   whisper=dict(sha256=whisper.model_sha256, bytes=args.whisper.stat().st_size, init_ms=whisper_load),
                   zipformer=dict(files=zip_models, init_ms=zipformer_load), kitten_files=kitten_models,
                   voice_license="Apache-2.0", speed=SPEED, voice_previews=previews, engines=engines,
                   python_network_attempts=len(network_attempts))
    (args.output / "streaming-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
