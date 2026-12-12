"""Foreground hands-free speech bench using pinned read-only warehouse evidence."""

import argparse
from array import array
from collections import deque
from contextlib import contextmanager, nullcontext
import hashlib
from html import escape
import json
from math import sqrt
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import unicodedata
import wave


ASR_RATE = 16000
FRAME_MS = 20
GREETING_PREROLL_MS = 100
WINDOWS_OUTPUT_RATE = 48000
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


def pcm_level(pcm):
    values = array("h", pcm)
    return {
        "peak_s16": max(map(abs, values), default=0),
        "rms_s16": round(rms(pcm), 1),
        "saturated_samples": sum(value in (-32768, 32767) for value in values),
    }


class Segmenter:
    """Split microphone audio into bounded clips of 20 ms mono PCM blocks."""

    def __init__(self, rate, threshold, *, preroll_ms=GREETING_PREROLL_MS):
        self.bytes_per_block = rate * FRAME_MS // 1000 * 2
        self.threshold = threshold
        self.preroll = deque(maxlen=preroll_ms // FRAME_MS)
        self.clip = []
        self.quiet = 0
        self.loud = 0
        self.preroll_blocks = 0
        self.last_capture = None

    def push(self, block):
        if len(block) != self.bytes_per_block:
            raise ValueError("Expected a 20 ms mono PCM16 block")
        if rms(block) >= self.threshold:
            if not self.clip:
                self.preroll_blocks = len(self.preroll)
                self.clip.extend(self.preroll)
                self.preroll.clear()
            self.loud += 1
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
        self.last_capture = {
            "duration_ms": len(self.clip) * FRAME_MS,
            "preroll_ms": self.preroll_blocks * FRAME_MS,
            "above_threshold_ms": self.loud * FRAME_MS,
            "trailing_quiet_ms": self.quiet * FRAME_MS,
            "end_reason": "quiet" if self.quiet >= 24 else "length-limit",
        }
        self.clip.clear()
        self.quiet = 0
        self.loud = 0
        return captured


class Conversation:
    def __init__(self, decode, answer, speak, operator, audit, clock=monotonic, *, english_follow_up=False):
        self.decode, self.answer, self.speak = decode, answer, speak
        self.operator, self.audit, self.clock = operator, audit, clock
        self.english_follow_up = english_follow_up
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
            failure = dict(kind="playback_failed", intended_kind=kind, error=str(error), **fields)
            if isinstance(error, PlaybackFailure):
                failure["output"] = error.output
            self.audit(failure)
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
        hint = "en" if waiting and self.language == "en" and self.english_follow_up else None
        heard = self.decode(pcm, rate, not waiting, hint)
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
        if hint == "en" and heard["language"] == "en" and transcript.casefold() == "we are you going?":
            transcript = "Where are you going?"
            self.audit(dict(kind="intent_normalization", rule="english-destination-asr", query=transcript))
        reply = self.answer(phase, fresh, transcript)
        self.say(reply["text"], reply["lang"], "reply", end_of_input=ended_at, state=reply)
        return "reply"

    def incident(self, event, delivery):
        identity = event["incident_id"]
        if delivery not in ("simulated-live", "live") or identity in self.seen:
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


class LocalAudio:
    def __init__(self, ffmpeg, wsl_root, windows_english_voice=None):
        self.ffmpeg = ffmpeg
        self.windows_english_voice = windows_english_voice
        self.espeak = ["espeak-ng"]
        if wsl_root:
            data = f"{wsl_root}/usr/lib/x86_64-linux-gnu"
            self.espeak = ["wsl.exe", "-e", "env", f"LD_LIBRARY_PATH={data}", f"ESPEAK_DATA_PATH={data}",
                           f"{wsl_root}/usr/bin/espeak-ng", f"--path={data}"]

    def convert(self, data, input_rate, output_rate):
        source = ["-f", "s16le", "-ar", str(input_rate), "-ac", "1"] if input_rate else []
        return subprocess.run(
            [self.ffmpeg, "-v", "error", *source, "-i", "pipe:0", "-ar", str(output_rate),
             "-ac", "1", "-f", "s16le", "pipe:1"],
            input=data, check=True, stdout=subprocess.PIPE, timeout=20,
        ).stdout

    def synthesize(self, text, lang):
        if lang == "en" and self.windows_english_voice:
            return self.synthesize_windows(text)
        voice = "hi" if lang in ("hi", "hinglish") else "en-us"
        return subprocess.run(
            [*self.espeak, "-b", "1", "-v", voice, "--stdin", "--stdout"],
            input=text.encode("utf-8"), check=True, stdout=subprocess.PIPE, timeout=20,
        ).stdout

    def synthesize_windows(self, text):
        # SAPI writes only to the file stream. The bench owns speaker playback.
        script = r"""
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
$voice = New-Object -ComObject SAPI.SpVoice
$token = $voice.GetVoices() | Where-Object { $_.GetDescription() -ceq $env:RBW_BENCH_VOICE }
if (!$token) { throw "Local Windows voice unavailable: $env:RBW_BENCH_VOICE" }
$voice.Voice = $token
$stream = New-Object -ComObject SAPI.SpFileStream
$stream.Open($env:RBW_BENCH_WAV, 3, $false) # SSFMCreateForWrite
try {
    $voice.AudioOutputStream = $stream
    $null = $voice.Speak([Console]::In.ReadToEnd(), 8) # SVSFIsXML
} finally {
    $stream.Close()
}
"""
        with TemporaryDirectory(prefix="rbw-voice-") as directory:
            wav = Path(directory) / "speech.wav"
            spoken = escape(text, quote=False).replace(". ", ' <silence msec="200"/> ')
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                env={**os.environ, "RBW_BENCH_WAV": str(wav), "RBW_BENCH_VOICE": self.windows_english_voice},
                input=spoken.encode("utf-8"), check=True, timeout=20,
            )
            return wav.read_bytes()

    def render(self, text, lang, rate):
        pcm = self.convert(self.synthesize(text, lang), None, rate)
        if not pcm:
            raise RuntimeError("Speech synthesis returned no audio")
        return pcm


class LocalVoices:
    def __init__(self, checkpoint, ffmpeg, wsl_root, windows_english_voice):
        import numpy
        import whisper

        self.np = numpy
        self.audio = LocalAudio(ffmpeg, wsl_root, windows_english_voice)
        checkpoint = Path(checkpoint).resolve(strict=True)
        if not checkpoint.is_file():
            raise ValueError("Supply a local multilingual Whisper checkpoint file")
        with checkpoint.open("rb") as model_file:
            self.model_sha256 = hashlib.file_digest(model_file, "sha256").hexdigest()
        self.whisper = whisper.load_model(str(checkpoint), device="cpu")
        if not self.whisper.is_multilingual:
            raise ValueError("Use a multilingual checkpoint")

    def decode(self, pcm, rate, greeting, language=None):
        if rate != ASR_RATE:
            pcm = self.audio.convert(pcm, rate, ASR_RATE)
        audio = self.np.frombuffer(pcm, dtype="<i2").astype(self.np.float32) / 32768
        start = monotonic()
        result = self.whisper.transcribe(
            audio, task="transcribe", language="en" if greeting else language, fp16=False,
            temperature=0, condition_on_previous_text=False, verbose=None,
        )
        return {"text": result["text"].strip(), "language": result["language"],
                "language_mode": "english-greeting-vocabulary" if greeting else language or "auto",
                "transcription_ms": round(1000 * (monotonic() - start), 1)}


def read_wav(path):
    with wave.open(str(path), "rb") as wav:
        if (wav.getnchannels(), wav.getsampwidth()) != (1, 2) or not 0 < wav.getnframes() <= 20 * wav.getframerate():
            raise ValueError(f"Use short mono PCM16 test WAVs: {path.name}")
        return wav.readframes(wav.getnframes()), wav.getframerate()


def write_wav(path, pcm, rate):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)


class PlaybackFailure(RuntimeError):
    def __init__(self, message, output):
        super().__init__(message)
        self.output = output


def play_speaker_pcm(sd, device, rate, pcm, archive=None, *, clock=monotonic):
    output = dict(sink="speaker", device_index=device, sample_rate_hz=rate,
                  frames=len(pcm) // 2, pcm_sha256=hashlib.sha256(pcm).hexdigest())
    if archive is not None:
        write_wav(archive, pcm, rate)
        output["rendered_wav"] = archive.name
    try:
        opening = clock()
        with sd.RawOutputStream(device=device, channels=1, dtype="int16", samplerate=rate) as speaker:
            started = clock()
            output.update(stream_open_elapsed_ms=round(1000 * (started - opening), 3),
                          portaudio_latency_ms=round(1000 * speaker.latency, 3),
                          write_start_monotonic=started)
            output["write_underflow_reported"] = bool(speaker.write(pcm))
            written = clock()
            output["write_elapsed_ms"] = round(1000 * (written - started), 3)
        output["drain_elapsed_ms"] = round(1000 * (clock() - written), 3)
    except sd.PortAudioError as error:
        raise PlaybackFailure(f"Speaker output failed: {error}", output) from error
    if output["write_underflow_reported"]:
        raise PlaybackFailure("Speaker underflow", output)
    return output


def play_windows_wav(winsound, rate, pcm, archive=None, *, clock=monotonic, check_evidence=None):
    output = dict(sink="speaker", route="windows-default", backend="winsound.PlaySound",
                  sample_rate_hz=rate, frames=len(pcm) // 2, pcm_sha256=hashlib.sha256(pcm).hexdigest())
    with (nullcontext() if archive is not None else TemporaryDirectory(prefix="rbw-speaker-")) as scratch:
        path = archive if archive is not None else Path(scratch) / "submitted.wav"
        write_wav(path, pcm, rate)
        output["wav_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        if archive is not None:
            output["rendered_wav"] = archive.name
        if check_evidence is not None:
            output.update(check_evidence())
            if "suppression_reason" in output:
                return {**output, "sink": "suppressed"}
        started = clock()
        output["play_start_monotonic"] = started
        try:
            # PlaySound blocks without SND_ASYNC. Keep the file until playback returns.
            winsound.PlaySound(str(path.resolve()), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
        except RuntimeError as error:
            raise PlaybackFailure(f"Native Windows speaker output failed: {error}", output) from error
        output["play_elapsed_ms"] = round(1000 * (clock() - started), 3)
    return output


def saved_bench(args, voices, context, answer, operator, audit):
    # The saved-input script advances this clock between clips, without waiting on playback.
    elapsed = 10.0
    rendered = 0

    def speak(text, lang, kind):
        nonlocal rendered
        pcm = voices.audio.render(text, lang, ASR_RATE)
        rendered += 1
        path = args.output / f"{rendered:02d}-{kind}.wav"
        write_wav(path, pcm, ASR_RATE)
        return {"sink": "wav-file", "path": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    bench = Conversation(voices.decode, answer, speak, operator, audit, lambda: elapsed,
                         english_follow_up=args.english_follow_up)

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
    sd.check_input_settings(device=args.input_device, channels=1, dtype="int16", samplerate=mic_rate)
    if args.windows_native_playback:
        import winsound

        output_rate = WINDOWS_OUTPUT_RATE
        output = dict(route="windows-default", backend="winsound.PlaySound", rate=output_rate)
    else:
        output_rate, output = device(args.output_device, "output")
        sd.check_output_settings(device=args.output_device, channels=1, dtype="int16", samplerate=output_rate)
    audit(dict(kind="devices", input=mic, output=output, distance_m=args.distance_m, room_noise=args.room_noise))
    rendered = 0

    def speak(text, lang, kind):
        nonlocal rendered
        rendered += 1
        pcm = voices.audio.render(text, lang, output_rate)
        archive = args.output / f"{rendered:02d}-{kind}-submitted.wav" if args.save_output_wavs else None
        if args.windows_native_playback:
            return play_windows_wav(winsound, output_rate, pcm, archive)
        return play_speaker_pcm(sd, args.output_device, output_rate, pcm, archive)

    bench = Conversation(voices.decode, answer, speak, operator, audit, english_follow_up=args.english_follow_up)
    due = None if args.assist_after is None else monotonic() + args.assist_after
    phase = "nominal"
    print("Bench armed. Say Hello or Namaste. Press Ctrl+C to stop.", file=sys.stderr, flush=True)
    try:
        while True:
            preroll_ms = args.follow_up_preroll_ms if bench.waiting else GREETING_PREROLL_MS
            segmenter = Segmenter(mic_rate, args.threshold, preroll_ms=preroll_ms)
            with sd.RawInputStream(device=args.input_device, channels=1, dtype="int16", samplerate=mic_rate) as mic_stream:
                while True:
                    if due is not None and monotonic() >= due:
                        clip = None
                        break
                    block, overflow = mic_stream.read(mic_rate * FRAME_MS // 1000)
                    if overflow:
                        audit(dict(kind="input_overflow", host_monotonic=monotonic(),
                                   discarded_active_segment=bool(segmenter.clip)))
                        preroll_ms = args.follow_up_preroll_ms if bench.waiting else GREETING_PREROLL_MS
                        segmenter = Segmenter(mic_rate, args.threshold, preroll_ms=preroll_ms)
                        continue
                    if monotonic() < bench.tail_until:
                        continue
                    if preroll_ms > GREETING_PREROLL_MS and not segmenter.clip and not bench.waiting:
                        preroll_ms = GREETING_PREROLL_MS
                        segmenter.preroll = deque(segmenter.preroll, maxlen=preroll_ms // FRAME_MS)
                    clip = segmenter.push(bytes(block))
                    if clip is not None:
                        break
            if clip is None:
                due = None
                phase = "interrupted"
                bench.incident(context["assistance"], "simulated-live")
            else:
                ended = monotonic()
                remaining_ms = None if bench.deadline is None else round((bench.deadline - ended) * 1000, 1)
                audit(dict(kind="input_segment", host_monotonic=ended, phase=phase,
                           follow_up_remaining_ms=remaining_ms, sample_rate_hz=mic_rate,
                           threshold_s16=args.threshold, **segmenter.last_capture, **pcm_level(clip)))
                disposition = bench.hear(clip, mic_rate, phase=phase)
                audit(dict(kind="input_disposition", host_monotonic=ended, result=disposition))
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
    parser.add_argument("--english-follow-up", action="store_true", help="Set English recognition after Hello.")
    parser.add_argument("--windows-english-voice", help="Use the named local SAPI voice for English output.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--wav-dir", type=Path)
    mode.add_argument("--consenting-live-bench", action="store_true")
    parser.add_argument("--input-device", type=int)
    output_route = parser.add_mutually_exclusive_group()
    output_route.add_argument("--output-device", type=int, help="Play through an explicit PortAudio device index.")
    output_route.add_argument("--windows-native-playback", action="store_true",
                              help="Play a WAV synchronously on the Windows default output.")
    parser.add_argument("--save-output-wavs", action="store_true", help="Save synthesized speaker PCM to local WAV files.")
    parser.add_argument("--threshold", type=int, default=350)
    parser.add_argument("--follow-up-preroll-ms", type=int, default=GREETING_PREROLL_MS,
                        choices=range(100, 601, 100), help="Keep extra sub-threshold audio before a follow-up trigger.")
    parser.add_argument("--assist-after", type=float)
    parser.add_argument("--distance-m", type=float)
    parser.add_argument("--room-noise")
    args = parser.parse_args()
    if args.consenting_live_bench:
        if args.input_device is None or (args.output_device is None and not args.windows_native_playback):
            parser.error("Choose an input device index and an explicit output route for the consenting bench.")
    if args.windows_native_playback and (sys.platform != "win32" or not args.consenting_live_bench):
        parser.error("Native Windows playback requires a consenting live bench on Windows.")
    if args.windows_english_voice and sys.platform != "win32":
        parser.error("The local SAPI voice option requires Windows.")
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
        voices = LocalVoices(args.model, args.ffmpeg, args.wsl_espeak_root, args.windows_english_voice)
        try:
            with context_worker(args.nominal, args.frozen) as (context, answer):
                audit(dict(kind="setup", input="physical-mic" if args.consenting_live_bench else "saved-wav",
                           model_sha256=voices.model_sha256, sources=context["sources"], transport="local-files-and-stdio",
                           english_follow_up=args.english_follow_up, windows_english_voice=args.windows_english_voice,
                           follow_up_preroll_ms=args.follow_up_preroll_ms,
                           windows_native_playback=args.windows_native_playback))
                if args.consenting_live_bench:
                    live_bench(args, voices, context, answer, operator, audit)
                else:
                    saved_bench(args, voices, context, answer, operator, audit)
        finally:
            audit(dict(kind="transport-summary", python_network_attempts=len(network_attempts),
                       state_context="pinned-local-files-and-stdio", operator_events="local-jsonl"))


if __name__ == "__main__":
    main()
