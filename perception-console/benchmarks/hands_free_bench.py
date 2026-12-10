"""Foreground hands-free speech bench using pinned read-only warehouse evidence."""

import argparse
from array import array
from collections import deque
from contextlib import contextmanager
import hashlib
import json
from math import sqrt
from pathlib import Path
import subprocess
import sys
from time import monotonic
import unicodedata
import wave


ASR_RATE = 16000
FRAME_MS = 20
FOLLOW_UP_SECONDS = 6
SPEAKER_TAIL_SECONDS = 0.4
GREETING = {
    "hello": ("en", "Hello. How can I help?"),
    "namaste": ("hi", "नमस्ते। बताइए, मैं कैसे मदद करूँ?"),
    "नमस्ते": ("hi", "नमस्ते। बताइए, मैं कैसे मदद करूँ?"),
}
REPEAT = {
    "en": "I didn’t catch that. Say hello to try again.",
    "hi": "मैं समझ नहीं पाया। फिर से पूछने के लिए नमस्ते कहें।",
}


def normalized(text):
    return " ".join("".join(
        char if unicodedata.category(char)[0] in "LMN" else " "
        for char in unicodedata.normalize("NFKC", text).casefold()
    ).split())


def rms(pcm):
    values = array("h", pcm)
    return sqrt(sum(value * value for value in values) / len(values)) if values else 0


class Segmenter:
    """Split microphone audio into bounded clips of 20 ms mono PCM blocks."""

    def __init__(self, rate, threshold):
        self.bytes_per_block = rate * FRAME_MS // 1000 * 2
        self.threshold = threshold
        self.preroll = deque(maxlen=5)
        self.clip = []
        self.quiet = 0

    def push(self, block):
        if len(block) != self.bytes_per_block:
            raise ValueError("Expected a 20 ms mono PCM16 block")
        if rms(block) >= self.threshold:
            if not self.clip:
                self.clip.extend(self.preroll)
                self.preroll.clear()
            self.quiet = 0
        elif not self.clip:
            self.preroll.append(block)
            return None
        else:
            self.quiet += 1
        self.clip.append(block)
        if self.quiet < 24 and len(self.clip) < 400:
            return None
        captured = b"".join(self.clip)
        self.clip.clear()
        self.quiet = 0
        return captured


class Conversation:
    def __init__(self, decode, answer, speak, operator, audit, clock=monotonic):
        self.decode, self.answer, self.speak = decode, answer, speak
        self.operator, self.audit, self.clock = operator, audit, clock
        self.deadline = None
        self.language = "en"
        self.speaking = False
        self.tail_until = 0
        self.seen = set()

    @property
    def waiting(self):
        return self.deadline is not None and self.clock() <= self.deadline

    def say(self, text, lang, kind, **fields):
        self.speaking = True
        try:
            output = self.speak(text, lang, kind)
            self.audit(dict(kind=kind, text=text, language=lang, output=output, **fields))
            return True
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            self.audit(dict(kind="playback_failed", intended_kind=kind, error=str(error), **fields))
            return False
        finally:
            self.tail_until = self.clock() + SPEAKER_TAIL_SECONDS
            self.speaking = False

    def hear(self, pcm, rate, *, origin="mic", phase="nominal", fresh=True):
        ended_at = self.clock()
        if origin == "speaker" or self.speaking or ended_at < self.tail_until:
            return "playback"
        waiting = self.waiting
        if not waiting:
            self.deadline = None
        if rms(pcm) < 50 or len(pcm) < rate * 0.2:
            return "silence"
        heard = self.decode(pcm, rate, not waiting)
        transcript = heard["text"]
        self.audit(dict(kind="transcript", phase=phase, expecting="follow-up" if waiting else "greeting", **heard))
        if not waiting:
            greeting = GREETING.get(normalized(transcript))
            if greeting is None:
                return "background"
            self.language, text = greeting
            if self.say(text, self.language, "acknowledgement", end_of_input=ended_at):
                self.deadline = self.clock() + FOLLOW_UP_SECONDS
            return "greeting"
        self.deadline = None
        if not normalized(transcript):
            self.say(REPEAT[self.language], self.language, "repeat", end_of_input=ended_at)
            return "unclear"
        reply = self.answer(phase, fresh, transcript)
        self.say(reply["text"], reply["lang"], "reply", end_of_input=ended_at, state=reply)
        return "reply"

    def incident(self, event, delivery):
        identity = event["incident_id"]
        if delivery != "simulated-live" or identity in self.seen:
            return False
        self.operator({**event, "delivery": delivery})
        self.seen.add(identity)
        self.deadline = None
        self.say(event["text"], "en", "assistance", incident_id=identity)
        return True


@contextmanager
def context_worker(nominal, frozen):
    script = Path(__file__).with_name("hands-free-context.mjs")
    with subprocess.Popen(
        ["node", str(script), str(nominal), str(frozen)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
    ) as process:
        try:
            def read():
                line = process.stdout.readline()
                if not line:
                    raise RuntimeError("Read-only replay context exited")
                return json.loads(line)

            def answer(phase, fresh, transcript):
                process.stdin.write(json.dumps(dict(phase=phase, fresh=fresh, transcript=transcript)) + "\n")
                process.stdin.flush()
                return read()

            yield read(), answer
        finally:
            process.stdin.close()


class LocalVoices:
    def __init__(self, checkpoint, ffmpeg, wsl_root):
        import numpy
        import whisper

        self.np = numpy
        self.ffmpeg = ffmpeg
        self.espeak = ["espeak-ng"]
        if wsl_root:
            data = f"{wsl_root}/usr/lib/x86_64-linux-gnu"
            self.espeak = ["wsl.exe", "-e", "env", f"LD_LIBRARY_PATH={data}", f"ESPEAK_DATA_PATH={data}",
                           f"{wsl_root}/usr/bin/espeak-ng", f"--path={data}"]
        checkpoint = Path(checkpoint).resolve(strict=True)
        if not checkpoint.is_file():
            raise ValueError("Supply a local multilingual Whisper checkpoint file")
        with checkpoint.open("rb") as model_file:
            self.model_sha256 = hashlib.file_digest(model_file, "sha256").hexdigest()
        self.whisper = whisper.load_model(str(checkpoint), device="cpu")
        if not self.whisper.is_multilingual:
            raise ValueError("Use a multilingual checkpoint")

    def convert(self, data, input_rate, output_rate):
        source = ["-f", "s16le", "-ar", str(input_rate), "-ac", "1"] if input_rate else []
        return subprocess.run(
            [self.ffmpeg, "-v", "error", *source, "-i", "pipe:0", "-ar", str(output_rate),
             "-ac", "1", "-f", "s16le", "pipe:1"],
            input=data, check=True, stdout=subprocess.PIPE, timeout=20,
        ).stdout

    def decode(self, pcm, rate, greeting):
        if rate != ASR_RATE:
            pcm = self.convert(pcm, rate, ASR_RATE)
        audio = self.np.frombuffer(pcm, dtype="<i2").astype(self.np.float32) / 32768
        start = monotonic()
        result = self.whisper.transcribe(
            audio, task="transcribe", language="en" if greeting else None, fp16=False,
            temperature=0, condition_on_previous_text=False, verbose=None,
        )
        return {"text": result["text"].strip(), "language": result["language"],
                "language_mode": "english-greeting-vocabulary" if greeting else "auto",
                "transcription_ms": round(1000 * (monotonic() - start), 1)}

    def render(self, text, lang, rate):
        voice = "hi" if lang in ("hi", "hinglish") else "en-us"
        wave_bytes = subprocess.run(
            [*self.espeak, "-b", "1", "-v", voice, "--stdin", "--stdout"],
            input=text.encode("utf-8"), check=True, stdout=subprocess.PIPE, timeout=20,
        ).stdout
        pcm = self.convert(wave_bytes, None, rate)
        if not pcm:
            raise RuntimeError("Speech synthesis returned no audio")
        return pcm


def read_wav(path):
    with wave.open(str(path), "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth()) != (1, 2) or not 0 < wav.getnframes() <= 20 * wav.getframerate():
            raise ValueError(f"Use short mono PCM16 test WAVs: {path.name}")
        return wav.readframes(wav.getnframes()), wav.getframerate()


def write_wav(path, pcm, rate):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)


def saved_bench(args, voices, context, answer, operator, audit):
    # The saved-input script advances this clock between clips, without waiting on playback.
    elapsed = 10.0
    rendered = 0

    def speak(text, lang, kind):
        nonlocal rendered
        pcm = voices.render(text, lang, ASR_RATE)
        rendered += 1
        path = args.output / f"{rendered:02d}-{kind}.wav"
        write_wav(path, pcm, ASR_RATE)
        return {"sink": "wav-file", "path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    bench = Conversation(voices.decode, answer, speak, operator, audit, lambda: elapsed)

    def hear(clip, expected, **state):
        nonlocal elapsed
        elapsed += 1
        result = bench.hear(*read_wav(args.wav_dir / f"{clip}.wav"), **state)
        audit(dict(kind="case", clip=clip, expected=expected, actual=result))
        return result

    hear("silence", "silence")
    hear("room-noise", "silence")
    hear("bystander", "background")
    hear("hello", "playback", origin="speaker")
    hear("hello", "greeting")
    hear("en-destination", "reply")
    hear("namaste", "greeting")
    if not bench.waiting:
        hear("hello", "greeting")
    hear("hi-stop", "reply", phase="interrupted")
    hear("hello", "greeting")
    hear("hinglish-recent", "reply", phase="restored")
    hear("hello", "greeting")
    hear("en-destination", "reply", fresh=False)
    hear("hello", "greeting")
    hear("movement-control", "reply")
    incident = context["assistance"]
    elapsed += 1
    decisions = [bench.incident(incident, mode) for mode in ("historical", "simulated-live", "simulated-live")]
    audit(dict(kind="assistance-check", decisions=decisions, audio_inputs_while_delivering=0))


def live_bench(args, voices, context, answer, operator, audit):
    import sounddevice as sd

    def device(index, kind):
        info = sd.query_devices(index, kind)
        host = sd.query_hostapis(info["hostapi"])["name"]
        rate = int(info["default_samplerate"])
        return rate, dict(index=index, name=info["name"], host=host, rate=rate)

    mic_rate, mic = device(args.input_device, "input")
    output_rate, output = device(args.output_device, "output")
    sd.check_input_settings(device=args.input_device, channels=1, dtype="int16", samplerate=mic_rate)
    sd.check_output_settings(device=args.output_device, channels=1, dtype="int16", samplerate=output_rate)
    audit(dict(kind="devices", input=mic, output=output, distance_m=args.distance_m, room_noise=args.room_noise))

    def speak(text, lang, kind):
        pcm = voices.render(text, lang, output_rate)
        try:
            with sd.RawOutputStream(device=args.output_device, channels=1, dtype="int16", samplerate=output_rate) as speaker:
                started = monotonic()
                if speaker.write(pcm):
                    raise RuntimeError("Speaker underflow")
        except sd.PortAudioError as error:
            raise RuntimeError(f"Speaker output failed: {error}") from error
        return {"sink": "speaker", "write_start_monotonic": started}

    bench = Conversation(voices.decode, answer, speak, operator, audit)
    due = None if args.assist_after is None else monotonic() + args.assist_after
    phase = "nominal"
    print("Bench armed. Say Hello or Namaste. Press Ctrl+C to stop.", file=sys.stderr, flush=True)
    try:
        while True:
            segmenter = Segmenter(mic_rate, args.threshold)
            with sd.RawInputStream(device=args.input_device, channels=1, dtype="int16", samplerate=mic_rate) as mic_stream:
                while True:
                    if due is not None and monotonic() >= due:
                        clip = None
                        break
                    block, overflow = mic_stream.read(mic_rate * FRAME_MS // 1000)
                    if overflow:
                        segmenter = Segmenter(mic_rate, args.threshold)
                        continue
                    if monotonic() < bench.tail_until:
                        continue
                    clip = segmenter.push(bytes(block))
                    if clip is not None:
                        break
            if clip is None:
                due = None
                phase = "interrupted"
                bench.incident(context["assistance"], "simulated-live")
            else:
                bench.hear(clip, mic_rate, phase=phase)
    except KeyboardInterrupt:
        audit(dict(kind="stopped"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("nominal", type=Path)
    parser.add_argument("frozen", type=Path)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--wsl-espeak-root")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--wav-dir", type=Path)
    mode.add_argument("--consenting-live-bench", action="store_true")
    parser.add_argument("--input-device", type=int)
    parser.add_argument("--output-device", type=int)
    parser.add_argument("--threshold", type=int, default=350)
    parser.add_argument("--assist-after", type=float)
    parser.add_argument("--distance-m", type=float)
    parser.add_argument("--room-noise")
    args = parser.parse_args()
    if args.consenting_live_bench and (args.input_device is None or args.output_device is None):
        parser.error("Choose explicit input and output device indexes for the consenting bench.")
    args.output.mkdir(parents=True, exist_ok=False)
    with (args.output / "audio-receipt.jsonl").open("x", encoding="utf-8") as audio_log, (
        args.output / "operator-events.jsonl"
    ).open("x", encoding="utf-8") as event_log:
        def record(target, row):
            target.write(json.dumps(row, ensure_ascii=False) + "\n")
            target.flush()

        def audit(row):
            record(audio_log, row)

        def operator(row):
            record(event_log, row)

        network_attempts = []

        def deny_network(event, _):
            if event in {"socket.connect", "socket.bind", "socket.sendto"}:
                network_attempts.append(event)
                audit(dict(kind="network_attempt_blocked", event=event))
                raise RuntimeError("The hands-free bench uses local files and standard I/O only")

        sys.addaudithook(deny_network)
        voices = LocalVoices(args.model, args.ffmpeg, args.wsl_espeak_root)
        try:
            with context_worker(args.nominal, args.frozen) as (context, answer):
                audit(dict(kind="setup", input="physical-mic" if args.consenting_live_bench else "saved-wav",
                           model_sha256=voices.model_sha256, sources=context["sources"], transport="local-files-and-stdio"))
                if args.consenting_live_bench:
                    live_bench(args, voices, context, answer, operator, audit)
                else:
                    saved_bench(args, voices, context, answer, operator, audit)
        finally:
            audit(dict(kind="transport-summary", python_network_attempts=len(network_attempts),
                       state_context="pinned-local-files-and-stdio", operator_events="local-jsonl"))


if __name__ == "__main__":
    main()
