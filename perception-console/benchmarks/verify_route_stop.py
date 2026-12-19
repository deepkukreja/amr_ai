"""Verify the kinematic motion trace and its read-only source-rate Fleet replay."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import wave

from route_stop import stopped_frames
from stream_kitten import playout


def read(path):
    return json.loads(path.read_bytes())


def delivery_evidence(trial, delivery, session, recording_sha):
    replay = trial/"capture/replay.json"
    frames = read(replay)["frames"]
    receipt = read(delivery/"jetson-fleet-verified.json")
    voice = read(delivery/"voice/voice-receipt.json")
    fleet = read(delivery/"fleet-receipt.json")
    incident = receipt["incident"]
    assert receipt["capture_sha256"] == sha256(replay.read_bytes()).hexdigest()
    assert incident["mission_id"] == "receiving_to_storage:"+session
    assert incident["stop"]["recording_sha256"] == recording_sha
    assert incident["destination"] == "Storage" and incident["observation"]["identity"] == "unknown"
    assert incident == fleet["incident"] and fleet["methods"] == ["GET"]
    assert fleet["oneAlert"] and fleet["cleared"] and fleet["reconnectSequence"] > fleet["sequence"]
    assert voice["deliveries"] == [dict(incident, delivery="simulated-live")]
    assert voice["playback_submissions"] == 1 and voice["repeats_suppressed"] > 0
    assert voice["motion_requests"] == voice["microphone_inputs"] == 0
    announcement, = voice["speech"]
    assert announcement["text"] == incident["text"] and announcement["incident_id"] == incident["incident_id"]
    audio = announcement["output"]
    assert audio == receipt["speech"]["output"] and audio["complete"] and not audio["prepared_hit"]
    assert audio["sink"] == "alsa-null" and audio["route"] == "null" and (receipt["replay_pacing"]["source_rate"] or receipt["replay_pacing"]["live_domain"] == 101)
    assert " ".join(c["text"] for c in audio["chunks"]) == incident["text"]
    wav = delivery/"voice"/audio["rendered_wav"]
    assert sha256(wav.read_bytes()).hexdigest() == audio["wav_sha256"] == receipt["file_loopback"]["wav_sha256"]
    by_id = {f["sequence"]: f for f in frames}
    prior = voice["first_frame"]
    with wave.open(str(wav), "rb") as fp:
        assert fp.getnchannels() == 1 and fp.getsampwidth() == 2 and fp.getframerate() == audio["sample_rate_hz"]
        for chunk in audio["chunks"]:
            assert sha256(fp.readframes(chunk["frames"])).hexdigest() == chunk["pcm_sha256"]
            evidence = chunk["evidence_at_submission"]
            assert evidence["session"] == session and evidence["sequence"] > prior
            prior = evidence["sequence"]
            active = by_id[prior]["obstruction"]
            assert 0 <= evidence["age_ms"] <= 1000
            assert active["cameraStampMs"] == active["lidarStampMs"] == evidence["paired_stamp_ms"]
            assert active["routeStop"]["missionId"] == incident["mission_id"]
            assert active["routeStop"]["goalId"] == incident["goal_id"]
            assert active["first"] == incident["observation"]["first"]
        assert not fp.readframes(1)
    timings = playout(audio["chunks"], audio["sample_rate_hz"])
    assert all(audio[key] == value for key, value in timings.items())
    clear = by_id[receipt["replay_pacing"]["first_clear_sequence"]]
    assert clear["obstruction"] is None and clear["sequence"] > prior
    window = clear["stampMs"] - by_id[voice["first_frame"]]["stampMs"]
    if receipt["replay_pacing"]["source_rate"]:
        return dict(delivery=receipt, window_ms=window, earliest_finish_before_clear=timings["earliest_finish_ms"] < window)
    timeline = read(trial/"capture/timeline.json")
    assert len(timeline) == len(frames)
    for row, frame in zip(timeline, frames):
        assert row["sequence"] == frame["sequence"] and row["source_ns"] == frame["stampMs"]*10**6
        assert row["active"] == bool(frame["obstruction"])
    assert all(0 < b["source_ns"]-a["source_ns"] <= 200_000_000 and b["monotonic_ns"] > a["monotonic_ns"]
               for a,b in zip(timeline, timeline[1:]))
    active = [row for row in timeline if row["active"]]
    assert len(active) == voice["repeats_suppressed"]+1
    assert all(abs(row["wheel"][1]) <= .01 and abs(row["wheel"][2]) <= .02 for row in active)
    assert not timeline[-1]["active"]
    return dict(delivery=receipt, timeline=timeline, source_window_ms=window,
                subscriber_window_ms=round((timeline[-1]["monotonic_ns"]-active[0]["monotonic_ns"])/1e6, 1))


def verify(trial, delivery):
    result = read(trial/"result.json")
    run = result["run"]
    trace = read(trial/"trace.json")
    assert sha256(json.dumps(trace).encode()).hexdigest() == result["trace_sha256"]
    raw = trial/"observations.json"
    digest = sha256(raw.read_bytes()).hexdigest()
    assert digest == result["recording_sha256"]
    assert stopped_frames(run, read(raw), digest) == read(trial/"capture/replay.json")["frames"]
    assert all(b[0]-a[0] == 50 for a,b in zip(trace, trace[1:]))
    stop, still = result["stop_ms"], result["standstill_ms"]
    removal, clear = result["object_remove_ms"], result["confirmed_clear_ms"]
    assert result["object_insert_ms"] < stop < still < removal < clear == result["fresh_lease_ms"]
    assert any(speed > .05 for ms, _, speed, _, _ in trace if ms < stop)
    assert all(cmd == 0 and state == "STOPPED" for ms, _, _, cmd, state in trace if stop <= ms < clear)
    assert all(speed == 0 for ms, _, speed, _, _ in trace if still <= ms < clear)
    assert any(speed > .05 for ms, _, speed, _, _ in trace if ms > clear)
    assert result["clearance_m"] > 0 and result["final_state"] == "IDLE" and result["final_speed"] == 0
    assert abs(result["final_x_m"]-2) <= .03
    assert {(r["authorization"], r["missing_after_removal"]) for r in result["controls"]} == {(False,False),(True,True)}
    for negative in result["controls"]:
        assert negative["final_state"] == "STOPPED" and negative["final_speed"] == 0
        assert "fresh_lease_ms" not in negative and "arrival_ms" not in negative
    evidence = delivery_evidence(trial, delivery, run["run_id"], digest)
    assert evidence["delivery"]["incident"]["stop"]["simulation"] == "kinematic"
    return dict(kinematic=result, **evidence)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("delivery", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = verify(args.trial, args.delivery)
    with args.output.open("x", encoding="utf-8") as out:
        out.write(json.dumps(report, indent=2)+"\n")
