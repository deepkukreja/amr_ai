from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from hands_free_bench import Conversation, Segmenter


SPEECH = b"\x00\x10" * 3200


class BenchTests(unittest.TestCase):
    def setUp(self):
        self.time = 0
        self.transcripts = iter(())
        self.spoken = []
        self.operator = []
        self.audit = []
        self.calls = []
        self.bench = Conversation(
            self.decode, self.answer, self.speak, self.operator.append, self.audit.append, lambda: self.time
        )

    def decode(self, pcm, rate, greeting):
        self.calls.append(("decode", greeting))
        return {"text": next(self.transcripts), "language": "en"}

    def answer(self, phase, fresh, text):
        self.calls.append((phase, fresh, text))
        return {"lang": "en", "text": "Storage" if fresh else "My destination is unknown."}

    def speak(self, text, lang, kind):
        self.spoken.append((kind, lang, text))
        return {"sink": "test"}

    def hear(self, text, **kwargs):
        self.transcripts = iter([text])
        return self.bench.hear(SPEECH, 16000, **kwargs)

    def test_greeting_opens_one_follow_up_and_uses_state_at_answer_time(self):
        self.assertEqual(self.hear("Hello."), "greeting")
        self.time += 1
        self.assertEqual(self.hear("Where are you going?", phase="interrupted", fresh=False), "reply")
        self.assertEqual(self.calls[-1], ("interrupted", False, "Where are you going?"))
        self.assertEqual(self.spoken[-1][2], "My destination is unknown.")
        self.time += 1
        self.assertEqual(self.hear("Where are you going?"), "background")

    def test_namaste_and_unintelligible_follow_up_receive_local_reply(self):
        self.assertEqual(self.hear("नमस्ते।"), "greeting")
        self.assertEqual(self.spoken[-1][1], "hi")
        self.time += 1
        self.assertEqual(self.hear(""), "unclear")
        self.assertEqual(self.spoken[-1][0], "repeat")
        self.time += 1
        self.assertEqual(self.hear(""), "background")

    def test_silence_bystander_playback_and_playback_tail_do_not_activate(self):
        self.assertEqual(self.bench.hear(bytes(len(SPEECH)), 16000), "silence")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.hear("I said hello to Mia."), "background")
        self.assertEqual(self.hear("Hello.", origin="speaker"), "playback")
        self.assertEqual(self.spoken, [])
        self.assertEqual(self.hear("Hello."), "greeting")
        self.assertEqual(self.hear("Hello."), "playback")
        self.time += 10
        self.assertEqual(self.hear("Where are you going?"), "background")

    def test_speaker_callback_cannot_recursively_wake_conversation(self):
        def speaker(text, lang, kind):
            self.assertEqual(self.bench.hear(SPEECH, 16000), "playback")
            return {"sink": "test"}
        self.bench.speak = speaker
        self.assertEqual(self.hear("Hello."), "greeting")
        self.assertEqual(self.calls, [("decode", True)])

    def test_assistance_reaches_both_sinks_once_without_any_speech(self):
        event = {"incident_id": "a", "text": "Please help."}
        self.assertFalse(self.bench.incident(event, "historical"))
        self.assertTrue(self.bench.incident(event, "simulated-live"))
        self.assertFalse(self.bench.incident(event, "simulated-live"))
        self.assertTrue(self.bench.incident({**event, "incident_id": "b"}, "simulated-live"))
        self.assertEqual(self.calls, [])
        self.assertEqual([item["incident_id"] for item in self.operator], ["a", "b"])
        self.assertEqual([kind for kind, _, _ in self.spoken], ["assistance", "assistance"])

    def test_playback_failure_does_not_duplicate_an_operator_event(self):
        def speaker(*args):
            raise RuntimeError("speaker unavailable")
        self.bench.speak = speaker
        event = {"incident_id": "a", "text": "Please help."}
        self.assertTrue(self.bench.incident(event, "simulated-live"))
        self.assertFalse(self.bench.incident(event, "simulated-live"))
        self.assertEqual(len(self.operator), 1)
        self.assertIn("speaker unavailable", str(self.audit))

    def test_segmenter_keeps_a_small_preroll_and_finalizes_on_quiet(self):
        segmenter = Segmenter(rate=16000, threshold=350)
        quiet = bytes(640)
        loud = b"\x00\x10" * 320
        for frame in [quiet] * 4 + [loud] * 8 + [quiet] * 23:
            self.assertIsNone(segmenter.push(frame))
        result = segmenter.push(quiet)
        self.assertTrue(result.startswith(quiet * 4 + loud))
        self.assertTrue(result.endswith(quiet * 24))


if __name__ == "__main__":
    unittest.main()
