import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from play_live_obstruction import run


def frame(sequence, incident_id, mode="LIVE", source="ROS_MONITOR", clock="ROS_SYSTEM", incident_clock=None):
    stamp = 100 * sequence
    incident = None if incident_id is None else {
        "incident_id": incident_id, "text": "I see an object.",
        "provenance": {"session": "session", "source": source, "clock": incident_clock or clock},
    }
    return {"provenance": "ROS_STREAM", "scenario": "ros-world", "session": "session", "stampMs": stamp,
            "mode": mode, "source": source, "clock": clock, "sequence": sequence, "obstructionIncident": incident,
            "obstruction": {"cameraStampMs": stamp, "lidarStampMs": stamp} if incident else None}


class LiveObstructionVoiceTests(unittest.TestCase):
    def run_bench(self, frames, render, playback_started, clock=lambda: 1.0):
        with TemporaryDirectory() as folder:
            output = Path(folder) / "receipt"
            args = SimpleNamespace(output=output, kitten_model=Path(folder), voice_id=4, ffmpeg="ffmpeg",
                                   windows_native_playback=False, alsa_device="null", port=1234, seconds=1,
                                   source="robot")
            with (patch("play_live_obstruction.world_frames", return_value=frames),
                  patch("play_live_obstruction.load_kitten"),
                  patch("play_live_obstruction.render_kitten", side_effect=render),
                  patch("play_live_obstruction.subprocess.Popen") as play):
                def start(command):
                    playback_started.set()
                    return process

                process = play.return_value
                process.wait.return_value = 0
                play.side_effect = start
                report = run(args, clock)
            if playback_started.is_set():
                play.assert_called_once_with(["aplay", "-q", "-D", "null", str(output / "live-obstruction-assistance.wav")])
            else:
                play.assert_not_called()
            self.assertEqual(report, json.loads((output / "voice-receipt.json").read_bytes()))
            self.assertTrue((output / "live-obstruction-assistance.wav").is_file())
            self.assertEqual(report["deliveries"][0]["incident_id"], "new")
            self.assertEqual(report["deliveries"][0]["delivery"], "live")
            self.assertEqual(len(report["deliveries"]), 1)
            self.assertEqual(report["repeats_suppressed"], 1)
            self.assertEqual(report["motion_requests"], 0)
            return report

    def test_active_playback_after_reconnect_ignores_old_duplicate_and_wrong_sources(self):
        advancing_after_reconnect = Event()
        playback_started = Event()

        def frames():
            yield frame(1, "simulated", "SIMULATION", "ROS_SENSOR_FIXTURE", "ROS_SIM")
            yield frame(2, "old")
            yield frame(3, "old")
            yield frame(4, "sim-clock", clock="ROS_SIM")
            yield frame(5, "wrong-provenance", incident_clock="ROS_SIM")
            yield frame(6, "new")
            yield None  # Transport disconnected and reconnected.
            yield frame(6, "new")
            yield frame(7, "new")
            advancing_after_reconnect.set()
            self.assertTrue(playback_started.wait(2))
            yield frame(8, None)

        def render(*_):
            self.assertTrue(advancing_after_reconnect.wait(2))
            return b"\x01\x10" * 500, 24000

        report = self.run_bench(frames(), render, playback_started)
        self.assertEqual(report["first_frame"], 6)
        self.assertEqual(report["playback_submissions"], 1)
        output = report["speech"][0]["output"]
        self.assertEqual(output["sink"], "alsa-null")
        self.assertEqual(output["evidence_at_submission"]["sequence"], 7)

    def test_clear_during_render_suppresses_playback_and_keeps_the_incident(self):
        render_started, frames_closed, playback_started = Event(), Event(), Event()

        def frames():
            try:
                yield frame(1, None)
                yield frame(2, "new")
                self.assertTrue(render_started.wait(2))
                yield frame(3, "new")
                yield frame(4, None)
            finally:
                frames_closed.set()

        def render(*_):
            render_started.set()
            self.assertTrue(frames_closed.wait(2))
            return b"\x01\x10" * 500, 24000

        report = self.run_bench(frames(), render, playback_started)
        self.assertTrue(report["evidence_cleared"])
        self.assertEqual(report["playback_submissions"], 0)
        output = report["speech"][0]["output"]
        self.assertEqual(output["sink"], "suppressed")
        self.assertEqual(output["suppression_reason"], "incident_cleared")
        self.assertEqual(output["evidence_at_submission"]["sequence"], 4)

    def test_no_advancing_source_stamp_expires_the_active_evidence(self):
        repeats_received, checked, playback_started = Event(), Event(), Event()
        clock = [1.0]

        def now():
            if clock[0] == 2.001:
                checked.set()
            return clock[0]

        def frames():
            yield frame(1, None)
            yield frame(2, "new")
            yield frame(3, "new")
            clock[0] = 2.001
            frozen = {**frame(4, "new"), "stampMs": 300}
            yield frozen
            repeats_received.set()
            self.assertTrue(checked.wait(2))
            yield frame(5, None)

        def render(*_):
            self.assertTrue(repeats_received.wait(2))
            return b"\x01\x10" * 500, 24000

        report = self.run_bench(frames(), render, playback_started, now)
        self.assertEqual(report["playback_submissions"], 0)
        output = report["speech"][0]["output"]
        self.assertEqual(output["suppression_reason"], "stale_evidence")
        self.assertEqual(output["evidence_at_submission"]["sequence"], 3)


if __name__ == "__main__":
    unittest.main()
