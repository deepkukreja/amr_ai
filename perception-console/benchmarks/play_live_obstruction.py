"""Announce one new synchronized obstruction from the live Fleet world stream."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import subprocess
import sys
from threading import Lock
from time import monotonic

from hands_free_bench import Conversation, LocalAudio, PlaybackFailure, WINDOWS_OUTPUT_RATE, play_windows_wav, write_wav
from kitten_voice import load_kitten, render_kitten


WORLD_PATH = "/api/v1/world?scenario=ros-world"
MAX_EVIDENCE_AGE_MS = 1000
SOURCES = {
    "simulation": ("ROS_SENSOR_FIXTURE", "SIMULATION", "ROS_SIM", "simulated-live"),
    "robot": ("ROS_MONITOR", "LIVE", "ROS_SYSTEM", "live"),
}


class PlaybackFreshness:
    def __init__(self, clock):
        self.clock = clock
        self.lock = Lock()
        self.frame = None
        self.received_at = None

    def observe(self, frame):
        with self.lock:
            if frame is None:
                self.received_at = None
                return False
            if self.frame and self.frame["session"] == frame["session"]:
                if frame["sequence"] <= self.frame["sequence"] or frame["stampMs"] <= self.frame["stampMs"]:
                    return False
            self.frame, self.received_at = frame, self.clock()
            return True

    def evidence(self, session, incident_id):
        """Read the latest evidence while holding the submission lock."""
        frame = self.frame
        if self.received_at is None:
            return {"suppression_reason": "stream_unavailable"}
        observed = {"session": frame["session"], "sequence": frame["sequence"], "stamp_ms": frame["stampMs"]}
        incident = frame.get("obstructionIncident")
        if frame["session"] != session or (incident and incident["incident_id"] != incident_id):
            return {"evidence_at_submission": observed, "suppression_reason": "incident_replaced"}
        if not incident:
            return {"evidence_at_submission": observed, "suppression_reason": "incident_cleared"}
        paired_stamp = frame["obstruction"]["cameraStampMs"]
        age = frame["stampMs"] - paired_stamp + 1000 * (self.clock() - self.received_at)
        observed.update(paired_stamp_ms=paired_stamp, age_ms=round(age, 1))
        return {"evidence_at_submission": observed, **({"suppression_reason": "stale_evidence"}
                                                       if age > MAX_EVIDENCE_AGE_MS else {})}


def world_frames(port, deadline):
    while monotonic() < deadline:
        connection = HTTPConnection("127.0.0.1", port, timeout=4)
        try:
            connection.request("GET", WORLD_PATH)
            response = connection.getresponse()
            if response.status != 200 or response.headers.get_content_type() != "text/event-stream":
                raise ValueError(f"Expected the Fleet ROS world stream, received HTTP {response.status}")
            while monotonic() < deadline:
                line = response.readline(900_000)
                if not line:
                    break
                if line.startswith(b"data: "):
                    yield json.loads(line[6:])
        except (TimeoutError, HTTPException):
            pass
        finally:
            connection.close()
        yield None


def run(args, clock=monotonic):
    args.output.mkdir(parents=True, exist_ok=False)
    wav = args.output / "live-obstruction-assistance.wav"
    if args.kitten_model:
        audio = load_kitten(args.kitten_model, threads=2)
        engine = "kitten-nano"
    else:
        audio = LocalAudio(args.ffmpeg, None, "Microsoft Zira Desktop - English (United States)")
        engine = "windows-zira"
    events, speech = [], []
    freshness = PlaybackFreshness(clock)

    def speak(text, language, _kind):
        incident = events[-1]

        def latest_evidence():
            with freshness.lock:
                return freshness.evidence(incident["provenance"]["session"], incident["incident_id"])

        started = monotonic()
        if args.kitten_model:
            pcm, rate = render_kitten(audio, text, args.voice_id)
        else:
            rate = WINDOWS_OUTPUT_RATE
            pcm = audio.render(text, language, rate)
        render_ms = round(1000 * (monotonic() - started), 1)
        if args.windows_native_playback:
            import winsound

            return {**play_windows_wav(winsound, rate, pcm, wav, check_evidence=latest_evidence),
                    "engine": engine, "render_ms": render_ms}
        write_wav(wav, pcm, rate)
        output = {"sink": "wav-file", "rendered_wav": wav.name, "engine": engine, "render_ms": render_ms,
                  "sample_rate_hz": rate, "frames": len(pcm) // 2,
                  "pcm_sha256": hashlib.sha256(pcm).hexdigest(), "wav_sha256": hashlib.sha256(wav.read_bytes()).hexdigest()}
        if args.kitten_model:
            output["voice_id"] = args.voice_id
        if not args.alsa_device:
            output.update(latest_evidence())
            if "suppression_reason" in output:
                output["sink"] = "suppressed"
            return output
        output.update(backend="aplay", route=args.alsa_device)
        started = monotonic()
        try:
            with freshness.lock:
                output.update(freshness.evidence(incident["provenance"]["session"], incident["incident_id"]))
                if "suppression_reason" in output:
                    output["sink"] = "suppressed"
                    return output
                process = subprocess.Popen(["aplay", "-q", "-D", args.alsa_device, str(wav)])
                output["sink"] = "alsa-null" if args.alsa_device == "null" else "speaker"
            with process:
                try:
                    code = process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    process.kill()
                    raise
                if code != 0:
                    raise subprocess.CalledProcessError(code, process.args)
        except (OSError, subprocess.SubprocessError) as error:
            raise PlaybackFailure(f"ALSA playback failed: {error}", output) from error
        output["play_elapsed_ms"] = round(1000 * (monotonic() - started), 1)
        return output

    bench = Conversation(None, None, speak, events.append, speech.append)
    session = None
    historical = set()
    delivered = set()
    repeats = 0
    cleared = False
    first_frame = None
    source, mode, source_clock, delivery = SOURCES[args.source]
    print("Waiting for new Fleet obstruction evidence.", flush=True)
    with ThreadPoolExecutor(max_workers=1) as worker, closing(world_frames(args.port, monotonic() + args.seconds)) as frames:
        for frame in frames:
            if frame is None:
                freshness.observe(None)
                continue
            if frame.get("provenance") != "ROS_STREAM" or frame.get("scenario") != "ros-world":
                continue
            if (frame.get("source"), frame.get("mode"), frame.get("clock")) != (source, mode, source_clock):
                continue
            incident = frame.get("obstructionIncident")
            if incident:
                origin = incident.get("provenance", {})
                if (origin.get("source"), origin.get("session"), origin.get("clock")) != (source, frame["session"], source_clock):
                    continue
            if not freshness.observe(frame):
                continue
            if session != frame["session"]:
                session = frame["session"]
                if incident:
                    historical.add(incident["incident_id"])
                continue
            if not incident:
                if delivered:
                    cleared = True
                    break
                continue
            identity = incident["incident_id"]
            if identity in historical:
                continue
            if identity in delivered:
                repeats += 1
                continue
            delivered.add(identity)
            worker.submit(bench.incident, incident, delivery)
            first_frame = frame["sequence"]
        if not cleared:
            freshness.observe(None)
    report = dict(source=WORLD_PATH, source_mode=source, session=session, first_frame=first_frame, deliveries=events, speech=speech,
                  repeats_suppressed=repeats, evidence_cleared=cleared, microphone_inputs=0, motion_requests=0,
                  playback_submissions=sum(item.get("output", {}).get("sink") in ("alsa-null", "speaker") for item in speech))
    (args.output / "voice-receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if len(events) != 1 or len(speech) != 1 or speech[0]["kind"] != "assistance" or not cleared or repeats < 1:
        raise RuntimeError("Expected one incident, suppression of repeats, and later evidence clearing")
    print(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--seconds", type=float, default=100)
    parser.add_argument("--source", choices=tuple(SOURCES), default="simulation")
    parser.add_argument("--kitten-model", type=Path, help="Local Kitten Nano sherpa-onnx directory")
    parser.add_argument("--voice-id", type=int, choices=range(8), default=4)
    playback = parser.add_mutually_exclusive_group()
    playback.add_argument("--windows-native-playback", action="store_true")
    playback.add_argument("--alsa-device", help="Explicit ALSA playback device, or null for a silent test")
    args = parser.parse_args()
    if sys.platform != "win32" and (args.windows_native_playback or not args.kitten_model):
        parser.error("Use a local --kitten-model on Linux; Windows playback is unavailable")
    if args.alsa_device and not sys.platform.startswith("linux"):
        parser.error("ALSA playback is available only on Linux")
    if args.source == "robot" and not args.kitten_model:
        parser.error("The robot source requires a local --kitten-model")
    run(args)
