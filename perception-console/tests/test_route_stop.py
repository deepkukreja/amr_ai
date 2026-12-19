"""No ROS or devices. Deliberately synthetic gate histories."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from route_stop import stopped_frames
from stream_kitten import playout, short_phrases


class StopTests(unittest.TestCase):
    def setUp(self):
        self.run_data = dict(run_id="run", mission_id="receiving_to_storage:run", simulation_kind="kinematic",
                             route={"id": "receiving_to_storage"}, supervisor={"first_inhibit": None},
                             goal=dict(admission=dict(accepted=True, sim_observed_s=.1), id="b"*32,
                                       terminal={"sim_observed_s": 2.5}))
        self.samples = []
        for i in range(1, 12):
            point = dict(eventId=1, trackId=2, first=dict(stampMs=600), observedRangeM=1.24)
            t = i*200_000_000
            self.samples.append(dict(stampMs=i*200, sequence=i, session="run", acquisitionNs=t,
                                     wheel=dict(speed=0 if 4 <= i <= 9 else .3, turn=0, stampNs=t),
                                     cloud=dict(points=[[2.6, 0, 0.7]]),
                                     obstruction=point if 3 <= i <= 8 else None))

    def accepted(self):
        return stopped_frames(self.run_data, self.samples, "c"*64)

    def test_one_stopped_episode(self):
        frames = self.accepted()
        self.assertEqual([f["sequence"] for f in frames if f["obstruction"]], [5, 6, 7, 8])
        stop = frames[4]["obstruction"]["routeStop"]
        self.assertEqual((stop["movingMs"], stop["stoppedMs"], stop["rangeM"]), (600, 800, 1.24))
        self.assertEqual(stop["missionId"], self.run_data["mission_id"])

    def test_unrelated_failure(self):
        self.run_data["goal"]["terminal"] = dict(sim_observed_s=.79, reason="OWNERSHIP_LOST_COMMAND_TIMEOUT")
        self.assertEqual(self.accepted(), [])
        self.run_data["goal"]["terminal"] = None
        self.run_data["supervisor"]["first_inhibit"] = dict(sim_observed_s=.72)
        self.assertEqual(self.accepted(), [])

    def test_missing_motion_or_sensor(self):
        self.samples[6]["wheel"] = None
        self.assertEqual(self.accepted(), [])
        for f in self.samples:
            f["obstruction"] = None
        self.assertEqual(self.accepted(), [])

    def test_cross_run_rejected(self):
        self.samples[5]["session"] = "other"
        with self.assertRaises(ValueError):
            self.accepted()

    def test_serial_playout_counts_starvation(self):
        self.assertEqual(playout([dict(frames=24000, submit_ms=100), dict(frames=4800, submit_ms=1400)], 24000),
                         dict(audio_ms=1200, gap_ms=300, earliest_finish_ms=1600))
        text = "I stopped. Unknown object ahead, 1.2 meters away. Please help."
        self.assertEqual(" ".join(short_phrases(text)), text)
