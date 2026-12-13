"""Benchmark uncached local English speech. The only playback route is ALSA null."""
import argparse
from contextlib import ExitStack, nullcontext
import hashlib
import json
from pathlib import Path
import re
import subprocess
from time import monotonic

from hands_free_bench import write_wav
from kitten_voice import load_kitten, render_kitten


def phrases(text):
    words = text.split()
    if not words or len(text) > 512:
        raise ValueError("Expected 1 to 512 characters of speech")
    while words:
        end = next((i for i, word in enumerate(words[:7], 1) if re.search(r"[.!?,;:]$", word)), None)
        if end is None:
            end = next((i for i in range(5, 1, -1)
                        if i < len(words) and words[i].lower() in ("about", "in", "and", "at", "near")), 5)
        yield " ".join(words[:end])
        words = words[end:]


def synthesize(tts, text, sid, wav, *, full=False, received=None, freshness=None, initial=None):
    start = monotonic() if received is None else received
    def elapsed():
        return round(1000 * (monotonic() - start), 1)

    pcm = bytearray()
    records = []
    result = dict(engine="kitten-nano", voice_id=sid, prepared_hit=False, backend="aplay", route="null",
                  sink="suppressed", chunks=records, mode="full" if full else "incremental")
    player = None
    previous = initial
    with ExitStack() as stack:
        for phrase in ([text] if full else phrases(text)):
            before = elapsed()
            data, rate = render_kitten(tts, phrase, sid)
            ready = elapsed()
            result.setdefault("first_pcm_ms", ready)
            record = dict(text=phrase, ready_ms=ready, render_ms=round(ready-before, 1),
                          pcm_sha256=hashlib.sha256(data).hexdigest(), frames=len(data)//2)
            records.append(record)
            if rate != result.setdefault("sample_rate_hz", rate):
                raise RuntimeError("Changed PCM rate")
            with freshness.changed if freshness else nullcontext():
                if freshness:
                    evidence = freshness.confirm(previous)
                    record.update(evidence)
                    if "suppression_reason" in evidence:
                        if player:
                            result["interrupted_reason"] = evidence["suppression_reason"]
                        else:
                            result.update(evidence)
                        break
                    previous = freshness.frame
                    result.setdefault("evidence_at_submission", evidence["evidence_at_submission"])
                if player is None:
                    player = stack.enter_context(subprocess.Popen(
                        ["aplay", "-q", "-D", "null", "-t", "raw", "-f", "S16_LE", "-c", "1", "-r", str(rate)],
                        stdin=subprocess.PIPE))
                record["submit_ms"] = elapsed()
                player.stdin.write(data)
                player.stdin.flush()
                result.setdefault("incident_to_submission_ms", record["submit_ms"])
                result["sink"] = "alsa-null"
                pcm.extend(data)
        if player:
            player.stdin.close()
            if player.wait(timeout=5):
                raise RuntimeError("ALSA null failed")
    result["total_ms"] = elapsed()
    result["render_ms"] = round(sum(r["render_ms"] for r in records), 1)
    result["complete"] = not ("suppression_reason" in result or "interrupted_reason" in result)
    if pcm:
        write_wav(wav, pcm, rate)
        result.update(rendered_wav=wav.name, frames=len(pcm)//2, pcm_sha256=hashlib.sha256(pcm).hexdigest(),
                      wav_sha256=hashlib.sha256(wav.read_bytes()).hexdigest())
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("texts", nargs="+")
    parser.add_argument("--voice-id", type=int, choices=range(8), default=4)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    before = monotonic()
    model = load_kitten(args.model, threads=2)
    receipt = dict(load_ms=round(1000*(monotonic()-before), 1), trials=[])
    for i, text in enumerate(args.texts):
        for full in (i % 2 == 1, i % 2 == 0):
            result = synthesize(model, text, args.voice_id, args.output / f"{i}-{int(full)}.wav", full=full)
            receipt["trials"].append(dict(text=text, **result))
            print(result["mode"], result["first_pcm_ms"], result["incident_to_submission_ms"], result["total_ms"], flush=True)
            (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2)+"\n", encoding="utf-8")
