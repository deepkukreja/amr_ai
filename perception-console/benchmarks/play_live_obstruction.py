"""Announce one new synchronized obstruction from the live Fleet world stream."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import sys
from time import monotonic

from hands_free_bench import Conversation, LocalAudio, WINDOWS_OUTPUT_RATE, play_windows_wav, write_wav


WORLD_PATH = "/api/v1/world?scenario=ros-world"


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


def run(args):
    args.output.mkdir(parents=True, exist_ok=False)
    wav = args.output / "live-obstruction-assistance.wav"
    audio = LocalAudio(args.ffmpeg, None, "Microsoft Zira Desktop - English (United States)")
    events, speech = [], []

    def speak(text, language, _kind):
        pcm = audio.render(text, language, WINDOWS_OUTPUT_RATE)
        if args.windows_native_playback:
            import winsound

            return play_windows_wav(winsound, WINDOWS_OUTPUT_RATE, pcm, wav)
        write_wav(wav, pcm, WINDOWS_OUTPUT_RATE)
        return {"sink": "wav-file", "rendered_wav": wav.name,
                "wav_sha256": hashlib.sha256(wav.read_bytes()).hexdigest()}

    bench = Conversation(None, None, speak, events.append, speech.append)
    session = None
    historical = set()
    delivered = set()
    repeats = 0
    cleared = False
    first_frame = None
    print("Waiting for new Fleet obstruction evidence.", flush=True)
    with ThreadPoolExecutor(max_workers=1) as worker, closing(world_frames(args.port, monotonic() + args.seconds)) as frames:
        for frame in frames:
            if frame.get("provenance") != "ROS_STREAM" or frame.get("scenario") != "ros-world":
                continue
            incident = frame.get("obstructionIncident")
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
            worker.submit(bench.incident, incident, "simulated-live")
            first_frame = frame["sequence"]
    report = dict(source=WORLD_PATH, session=session, first_frame=first_frame, deliveries=events, speech=speech,
                  repeats_suppressed=repeats, evidence_cleared=cleared, microphone_inputs=0, motion_requests=0)
    (args.output / "voice-receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if len(events) != 1 or len(speech) != 1 or speech[0]["kind"] != "assistance" or not cleared or repeats < 1:
        raise RuntimeError("Expected one spoken alert, suppression of repeats, and later evidence clearing")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--seconds", type=float, default=100)
    parser.add_argument("--windows-native-playback", action="store_true")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("This rehearsal uses local Windows speech synthesis")
    run(args)
