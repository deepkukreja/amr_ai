"""Verify a saved hands-free bench run against its source records and WAV outputs."""

import hashlib
import json
from pathlib import Path
import sys

from hands_free_bench import Conversation, read_wav, rms


def jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def check(output, nominal, frozen):
    rows = jsonl(output / "audio-receipt.jsonl")
    events = jsonl(output / "operator-events.jsonl")

    def select(kind):
        return [row for row in rows if row["kind"] == kind]

    setup, = select("setup")
    assert setup["input"] == "saved-wav"
    for phase, source in [("nominal", nominal), ("interrupted", frozen)]:
        assert setup["sources"][phase]["provenance"]["captureSha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert all(case["expected"] == case["actual"] for case in select("case"))
    assert not select("playback_failed")
    spoken = [row for row in rows if "output" in row]
    for row in spoken:
        sink = row["output"]
        assert sink["sink"] == "wav-file"
        file = output / sink["path"]
        assert hashlib.sha256(file.read_bytes()).hexdigest() == sink["sha256"]
        pcm, rate = read_wav(file)
        assert rms(pcm) > 50 and rate == 16000
    replies = select("reply")
    assert replies[0]["text"] == "I'm headed to Storage."
    assert replies[-2]["text"] == "My destination is unknown." and not replies[-2]["state"]["state_available"]
    assert select("transcript")[-1]["text"].lower() == "go to storage."
    assert replies[-1]["text"].startswith("You can ask")

    help_event, = events
    announcement, = select("assistance")
    assert help_event["type"] == "operator_assistance_requested"
    assert help_event["incident_id"] == announcement["incident_id"] and help_event["text"] == announcement["text"]
    source = json.loads(frozen.read_text(encoding="utf-8"))
    terminal = source["goal"]["terminal"]
    assert (help_event["run_id"], help_event["mission_id"], help_event["goal_id"]) == (
        source["run_id"], source["mission_id"], source["goal"]["id"]
    )
    assert help_event["supervisor_reason"] == terminal["reason"]
    assert help_event["supervisor_health"] == source["supervisor"]["first_inhibit"]["health_reason"]
    assert help_event["clocks"] == {
        "fixture_monotonic_ms": round(terminal["wall_monotonic_s"] * 1000),
        "ros_sim_source_ms": None, "ros_sim_observed_ms": round(terminal["sim_observed_s"] * 1000),
    }
    assert select("assistance-check")[0]["decisions"] == [False, True, False]
    transport, = select("transport-summary")
    assert transport["python_network_attempts"] == 0
    assert transport["state_context"] == "pinned-local-files-and-stdio"
    assert transport["operator_events"] == "local-jsonl"

    # The actual rendered acknowledgement must be ignored inside the playback tail.
    # A decoder invocation would fail this check even if it returned no greeting.
    audio = read_wav(output / select("acknowledgement")[0]["output"]["path"])
    def unexpected_decode(*_):
        raise AssertionError("Rendered speaker audio reached recognition")
    loopback = Conversation(unexpected_decode, None, lambda *_: {}, None, lambda *_: None, lambda: 1)
    assert loopback.say("Hello. How can I help?", "en", "acknowledgement")
    assert loopback.hear(*audio) == "playback"
    assert loopback.hear(*audio, origin="speaker") == "playback"
    print(json.dumps(dict(
        case_count=len(select("case")), rendered_wavs=len(spoken), operator_events=len(events),
        incident_id=help_event["incident_id"], python_network_attempts=0,
        loopback="rendered acknowledgement blocked before recognition",
        hindi_reply=replies[1]["text"], hinglish_reply=replies[2]["text"],
    ), ensure_ascii=True, indent=2))


if __name__ == "__main__":
    check(*(Path(value) for value in sys.argv[1:]))
