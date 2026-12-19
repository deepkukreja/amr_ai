"""Check the simultaneous Gazebo, speech and Fleet run against offline bag projections."""
import argparse
import json
from pathlib import Path
from route_stop import digest, load, stationary
from verify_route_stop import delivery_evidence


def verify(root, audit, trial):
    obs = load(audit/"observations.json")
    assert digest(root/"report.json") == obs["integration_sha256"]
    assert digest(audit/"frames.json") == obs["frames_sha256"]
    assert obs["bags"] == {f.name: digest(f) for f in (root/"rig_bag").glob("*.mcap")}
    assert obs["max_gap_ns"] <= 200_000_000 and not obs["incomplete_sets"]
    source = load(root/"report.json")
    events = source["incident"]
    assert events == load(root/"incident.json") and source["all_passed"]
    manifest = trial/"mission3.json"
    session = source["incident_identity"]["run_id"]
    assert session == obs["run_id"] == load(manifest)["run_id"] == events["clear"]["run_id"]
    proof = delivery_evidence(trial, trial/"delivery", session, digest(manifest))
    incident = proof["delivery"]["incident"]
    assert incident["mission_id"] == load(manifest)["mission_id"]
    first, second = source["goals"]
    assert incident["goal_id"] == first["goal_id"] == events["stop_request"]["goal"]
    assert first["goal_id"] != second["goal_id"] and first["goal"] == second["goal"] == [2,0,0]
    assert first["status"] == 6 and events["stop_ack"]["success"]
    assert events["stop_request"]["source"] == "fixture_forward_scan"
    assert 0 < events["stop_request"]["scan"]["forward_m"] < 1.55
    assert events["standstill"]["health"]["control_reason"] == "STOP_LATCHED"
    assert events["clear"]["scan"]["forward_m"] > 2
    assert second["accepted"] and second["preflight"]["refreshed"] and second["score"]["passed"]
    assert second["reason"] == "NAV2_SUCCEEDED" and second["terminal_health"]["control_reason"] == "RELEASED"
    assert stationary(second["terminal_standstill"])
    hold = events["standstill"]["wall_monotonic_s"]
    permission = events["explicit_new_goal_permission"]["wall_monotonic_s"]
    request = second["request"]["wall_monotonic_s"]
    assert hold < events["removed"]["wall_monotonic_s"] < events["clear"]["wall_monotonic_s"] < permission < request
    def rows(name, start, end):
        return [r for r in load(root/(name+"_samples.json")) if start <= r["at"] <= end]
    for name, check in (("wheel", stationary), ("drive", lambda r: r["x"] == r["z"] == 0)):
        samples = rows(name, hold, second["admission"]["wall_monotonic_s"])
        assert samples and all(check(r) for r in samples)
    assert any(r["state"]=="IDLE" and not r["inhibited"] for r in rows("health", permission, request))
    assert any(r["stamp"] > events["explicit_new_goal_permission"]["sim_observed_s"]
               for r in rows("amcl", permission, request))
    raw = {f["stampMs"]: f for f in load(audit/"frames.json")}
    active = [r for r in proof["timeline"] if r["active"]]
    assert hold < active[0]["monotonic_ns"]/1e9 < events["remove_request"]["wall_monotonic_s"]
    for frame in load(trial/"capture/replay.json")["frames"]:
        if frame["obstruction"]:
            recorded = raw[frame["stampMs"]]
            assert frame["camera"] == recorded["camera"] and frame["cloud"] == recorded["cloud"]
            assert {k:v for k,v in frame["obstruction"].items() if k!="routeStop"} == recorded["obstruction"]
    return dict(**proof, run_id=session, bag_sha256=obs["bags"], report_sha256=obs["integration_sha256"],
                event_sim_s={k:v["sim_observed_s"] for k,v in events.items()},
                event_monotonic_s={k:v["wall_monotonic_s"] for k,v in events.items()},
                first_terminal=first["terminal"], recovery_goal=second["goal_id"], admission=second["admission"],
                terminal=second["terminal"], score=second["score"], standstill=second["terminal_standstill"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "audit", "trial", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    result = verify(args.root, args.audit, args.trial)
    with args.output.open("x", encoding="utf-8") as out:
        out.write(json.dumps(result, indent=2)+"\n")
