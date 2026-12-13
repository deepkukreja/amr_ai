import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from play_live_obstruction import PlaybackFreshness
from stream_kitten import phrases, synthesize


def frame(seq, pair, active=True):
    return dict(session="run", sequence=seq, stampMs=seq * 200,
                obstructionIncident={"incident_id": "one", "text": "Stopped. Waiting."} if active else None,
                obstruction={"cameraStampMs": pair, "lidarStampMs": pair} if active else None)


class StreamTests(unittest.TestCase):
    def test_preserves_units_and_text(self):
        text = "I see a turquoise object about 1.9 meters away in my path. I need help."
        pieces = list(phrases(text))
        self.assertEqual(" ".join(pieces), text)
        self.assertIn("about 1.9 meters", pieces[1])
        for invalid in (" ", "x"*513):
            with self.assertRaises(ValueError):
                list(phrases(invalid))

    def stream(self, updates):
        guard = PlaybackFreshness(lambda: 0)
        first = frame(1, 200)
        guard.observe(first)
        events = iter(updates)
        def generate(*args):
            guard.observe(next(events))
            return bytes(480), 24000
        player = MagicMock()
        player.stdin = MagicMock(spec=io.BytesIO)
        player.wait.return_value = 0
        with tempfile.TemporaryDirectory() as tmp, patch("stream_kitten.render_kitten", side_effect=generate), \
                patch("stream_kitten.subprocess.Popen") as launch:
            launch.return_value.__enter__.return_value = player
            result = synthesize(None, "Stopped. Waiting.", 4, Path(tmp)/"a.wav", freshness=guard, initial=first)
        count = player.stdin.write.call_count
        self.assertEqual(launch.call_count, int(count > 0))
        self.assertEqual(count, sum("submit_ms" in part for part in result["chunks"]))
        return result, count

    def test_advancing_pairs_one_player(self):
        result, count = self.stream([frame(2, 400), frame(3, 600)])
        self.assertTrue(result["complete"])
        self.assertEqual(count, 2)

    def test_clear_freeze_and_loss_before_and_during_output(self):
        for failure, reason in [(frame(3, 600, False), "incident_cleared"), (None, "stream_unavailable"),
                                (frame(3, 400), "frozen_pair")]:
            result, count = self.stream([frame(2, 400), failure])
            self.assertEqual((count, result["interrupted_reason"]), (1, reason))
            self.assertFalse(result["complete"])
            result, count = self.stream([frame(2, 200) if reason == "frozen_pair" else failure])
            self.assertEqual((count, result["suppression_reason"]), (0, reason))
            self.assertFalse(result["complete"])
