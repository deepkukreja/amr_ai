"""Join an admitted simulated route and measured standstill to paired observations."""
from copy import deepcopy
from hashlib import file_digest
import json
from pathlib import Path


def stationary(wheel):
    return wheel and abs(wheel["speed"]) <= .01 and abs(wheel["turn"]) <= .02


def stopped_frames(run, observations, recording_sha256, *, latch=None):
    """Keep only the single contiguous stopped episode. Never generate a command."""
    goal = run["goal"]
    admission = goal.get("admission")
    if not admission or not admission["accepted"] or not goal["id"]:
        return []
    if run["route"]["id"] != "receiving_to_storage" or run["mission_id"] != "receiving_to_storage:" + run["run_id"]:
        raise ValueError("Mission does not match route and recording")
    start = admission["sim_observed_s"] * 1000
    terminal = goal.get("terminal")
    end = terminal["sim_observed_s"] * 1000 if terminal else float("inf")
    if latch:
        # The original navigation action terminated on STOP_LATCHED. Only the
        # independently measured stationary episode can outlive that action.
        end = latch["clear"]["sim_observed_s"] * 1000 + 300
    inhibit = run["supervisor"].get("first_inhibit")
    if inhibit:
        end = min(end, inhibit["sim_observed_s"] * 1000)
    frames = deepcopy(observations)
    moved = stopped = prior = identity = distance = None
    for index, frame in enumerate(frames):
        if frame["session"] != run["run_id"]:
            raise ValueError("Recording changed session")
        ms = frame["stampMs"]
        item, frame["obstruction"] = frame["obstruction"], None
        wheel = frame["wheel"]
        if prior is not None and not 0 < ms-prior <= 300:
            if identity:
                return []
            moved = stopped = None
        prior = ms
        if not start <= ms < end or not wheel or not 0 <= frame["acquisitionNs"]-wheel["stampNs"] <= 100_000_000:
            if identity:
                return []
            stopped = None
            continue
        wheel_ms = wheel["stampNs"] // 1_000_000
        if wheel_ms >= start and wheel["speed"] > .05:
            moved = wheel_ms
        if latch and wheel_ms < latch["standstill"]["sim_observed_s"]*1000:
            continue
        if not item or moved is None or not stationary(wheel) or wheel_ms < item["first"]["stampMs"]:
            if identity:
                if item or not stationary(wheel) or not frame.get("cloud", {}).get("points"):
                    return []
                break
            stopped = None
            continue
        if stopped is None:
            if wheel_ms - moved > 3000:
                continue
            stopped = wheel_ms
        if wheel_ms - stopped < 200:
            continue
        current = (item["eventId"], item["trackId"], item["first"])
        if identity and current != identity:
            return []
        if identity is None:
            distance = item["observedRangeM"]
        if abs(item["observedRangeM"] - distance) > .1:
            return []
        identity = current
        frame["obstruction"] = dict(item, routeStop=dict(
            missionId=run["mission_id"], goalId=goal["id"], recordingSha256=recording_sha256,
            simulation=run["simulation_kind"],
            movingMs=moved, stoppedMs=stopped, wheelMs=wheel_ms, speed=wheel["speed"], turn=wheel["turn"],
            rangeM=distance))
    else:
        return []
    # The caller retains the full raw observations for a separate clearance check.
    if not identity:
        return []
    if any(later["obstruction"] for later in frames[index+1:]):
        return []
    return frames


def load(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def gazebo_episode(root, trial):
    report = load(root/"report.json")
    observed = load(trial/"observations.json")
    assert observed["integration_sha256"] == digest(root/"report.json")
    assert observed["frames_sha256"] == digest(trial/"frames.json")
    bag, = (root/"rig_bag").glob("*.mcap")
    assert observed["bags"] == {bag.name: digest(bag)}
    events = report["incident"]
    assert events == load(root/"incident.json")
    identity = report["incident_identity"]
    run_id = identity["run_id"]
    assert observed["run_id"] == events["clear"]["run_id"] == run_id
    goal = report["goals"][0]
    assert goal == observed["goal"] and goal["accepted"]
    request, still, clear = (events[key] for key in ("stop_request", "standstill", "clear"))
    assert request["source"] == "fixture_forward_scan" and request["goal"] == goal["goal_id"]
    assert request["wheel"]["speed"] > .05 and 0 < request["scan"]["forward_m"] < 1.55
    assert events["stop_ack"]["success"] and still["terminal"] == goal["terminal"]
    assert goal["status"] == 6 and goal["error_code"] in (60001, 60002) and "TIMEOUT" not in goal["reason"]
    assert still["health"]["control_reason"] == "STOP_LATCHED" and clear["health"]["state"] == "STOPPED"
    assert still["drive"]["x"] == still["drive"]["z"] == 0 and stationary(still["wheel"])
    assert clear["scan"]["forward_m"] > 2 and clear["scan"]["stamp"] > events["removed"]["sim_observed_s"]
    order = ["insert_request", "stop_request", "stop_ack", "standstill", "remove_request", "removed", "clear"]
    for clock in ("wall_monotonic_s", "sim_observed_s"):
        times = [events[key][clock] for key in order]
        assert times == sorted(times)
    for name, check in (("wheel", stationary), ("drive", lambda row: row["x"] == row["z"] == 0)):
        samples = [row for row in load(root/(name+"_samples.json"))
                   if still["wall_monotonic_s"] <= row["at"] <= clear["wall_monotonic_s"]]
        assert samples and all(check(row) for row in samples)
    run = dict(identity, mission_id=observed["mission_id"], simulation_kind="gazebo",
               goal=dict(goal, id=goal["goal_id"]), supervisor=dict(first_inhibit=None))
    frames = stopped_frames(run, load(trial/"frames.json"), observed["bags"][bag.name], latch=events)
    if not frames:
        raise ValueError("No continuous stationary incident with positive clearance evidence")
    active = [f for f in frames if f["obstruction"]]
    assert active[-1]["stampMs"] >= events["remove_request"]["sim_observed_s"]*1000-300
    assert active[0]["stampMs"] >= still["sim_observed_s"]*1000
    capture = trial/"capture"
    capture.mkdir(exist_ok=False)
    (capture/"replay.json").write_text(json.dumps(dict(frames=frames)))
    print(run_id, len(active), active[0]["stampMs"], active[-1]["stampMs"])


if __name__ == "__main__":
    from argparse import ArgumentParser
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("trial", type=Path)
    args = parser.parse_args()
    gazebo_episode(args.root, args.trial)
