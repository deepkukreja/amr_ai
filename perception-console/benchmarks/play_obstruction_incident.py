"""Rehearse the blocked Storage operator alert through its existing replay API and a local voice."""

import argparse
import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import sys

from hands_free_bench import Conversation, LocalAudio, WINDOWS_OUTPUT_RATE, play_windows_wav, write_wav


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load_incident(port, capture_path, probe_path):
    capture_bytes = capture_path.read_bytes()
    probe_bytes = probe_path.read_bytes()
    capture = json.loads(capture_bytes)
    probe = json.loads(probe_bytes)
    if (capture["probe_sha256"] != digest(probe_bytes) or probe["run_id"] != capture["run_id"]
            or probe["occupied"] != capture["obstruction"] or probe["goals"][0]["terminal"] != capture["goal"]["terminal"]):
        raise ValueError("The capture is not bound to this Gazebo probe")
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", "/api/v1/behavior-replay")
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Behavior replay returned HTTP {response.status}")
        recordings = json.load(response)["recordings"]
    finally:
        connection.close()
    recording, = [item for item in recordings if item["id"] == "warehouse-blocked"]
    interrupted, = [item for item in recording["samples"] if item["event"] == "mission-interrupted"]
    incident = interrupted["assistance"]["operatorEvent"]
    if (incident["provenance"]["captureSha256"] != digest(capture_bytes)
            or incident["provenance"]["probeSha256"] != digest(probe_bytes)
            or incident["run_id"] != capture["run_id"]):
        raise ValueError("The operator API is serving a different recording")
    return incident


def run(args):
    incident = load_incident(args.port, args.capture, args.probe)
    args.output.mkdir(parents=True, exist_ok=False)
    wav = args.output / "obstruction-assistance.wav"
    audio = LocalAudio(args.ffmpeg, None, args.voice)
    events, audit = [], []

    def speak(text, language, kind):
        pcm = audio.render(text, language, WINDOWS_OUTPUT_RATE)
        if args.windows_native_playback:
            import winsound

            return play_windows_wav(winsound, WINDOWS_OUTPUT_RATE, pcm, wav)
        write_wav(wav, pcm, WINDOWS_OUTPUT_RATE)
        return dict(sink="wav-file", pcm_sha256=digest(pcm), wav_sha256=digest(wav.read_bytes()),
                    rendered_wav=wav.name, sample_rate_hz=WINDOWS_OUTPUT_RATE, frames=len(pcm) // 2)

    bench = Conversation(None, None, speak, events.append, audit.append)
    dispositions = [bench.incident(incident, mode) for mode in ("historical", "simulated-live", "simulated-live")]
    with (args.output / "operator-events.jsonl").open("x", encoding="utf-8") as output:
        for event in events:
            output.write(json.dumps(event) + "\n")
    receipt = dict(
        source=dict(path="/api/v1/behavior-replay", transport="loopback GET", recording="warehouse-blocked"),
        incident_id=incident["incident_id"], dispositions=dispositions, operator_events=len(events), speech=audit,
        microphone_inputs=0, motion_requests=0,
    )
    (args.output / "announcement-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    if dispositions != [False, True, False] or events != [{**incident, "delivery": "simulated-live"}]:
        raise RuntimeError("Expected exactly one matching assistance event")
    if len(audit) != 1 or audit[0]["kind"] != "assistance" or audit[0]["text"] != incident["text"]:
        raise RuntimeError("The spoken delivery did not complete; see the announcement receipt")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("capture", "probe", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--voice", default="Microsoft Zira Desktop - English (United States)")
    parser.add_argument("--windows-native-playback", action="store_true")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("This rehearsal uses a local Windows SAPI voice")
    run(args)
