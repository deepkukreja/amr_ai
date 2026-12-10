import hashlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
from hands_free_bench import Conversation, LocalAudio, PlaybackFailure, Segmenter, pcm_level, play_speaker_pcm, read_wav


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

    def decode(self, pcm, rate, greeting, language=None):
        self.calls.append(("decode", greeting, language))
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
        self.assertEqual(self.calls, [("decode", True, None)])

    def test_english_follow_up_hint_is_limited_to_one_hello_session(self):
        self.bench = Conversation(self.decode, self.answer, self.speak, self.operator.append,
                                  self.audit.append, lambda: self.time, english_follow_up=True)
        self.assertEqual(self.hear("Hello."), "greeting")
        self.time += 1
        self.assertEqual(self.hear("Where are you going?"), "reply")
        self.assertEqual(self.calls[-2], ("decode", False, "en"))
        self.time += 1
        self.assertEqual(self.hear("Namaste."), "greeting")
        self.assertEqual(self.calls[-1], ("decode", True, None))
        self.time += 1
        self.assertEqual(self.hear(""), "unclear")
        self.assertEqual(self.calls[-1], ("decode", False, None))
        self.time += 1
        self.assertEqual(self.hear("Where are you going?"), "background")
        self.assertEqual(self.calls[-1], ("decode", True, None))

    def test_local_windows_voice_is_selected_for_english_only(self):
        audio = LocalAudio("ffmpeg", None, "Microsoft Zira Desktop")
        with patch.object(audio, "synthesize_windows", return_value=b"windows") as windows, (
            patch("hands_free_bench.subprocess.run", return_value=SimpleNamespace(stdout=b"espeak"))
        ) as espeak:
            self.assertEqual(audio.synthesize("Hello.", "en"), b"windows")
            windows.assert_called_once_with("Hello.")
            for language in ("hi", "hinglish"):
                self.assertEqual(audio.synthesize("Namaste.", language), b"espeak")
                self.assertIn("hi", espeak.call_args.args[0])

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
            raise PlaybackFailure("speaker unavailable", {"frames": 2})
        self.bench.speak = speaker
        event = {"incident_id": "a", "text": "Please help."}
        self.assertTrue(self.bench.incident(event, "simulated-live"))
        self.assertFalse(self.bench.incident(event, "simulated-live"))
        self.assertEqual(len(self.operator), 1)
        self.assertIn("speaker unavailable", str(self.audit))
        self.assertEqual(self.audit[0]["output"], {"frames": 2})

    def test_segmenter_keeps_a_small_preroll_and_finalizes_on_quiet(self):
        segmenter = Segmenter(rate=16000, threshold=350)
        quiet = bytes(640)
        loud = b"\x00\x10" * 320
        for frame in [quiet] * 4 + [loud] * 8 + [quiet] * 23:
            self.assertIsNone(segmenter.push(frame))
        result = segmenter.push(quiet)
        self.assertTrue(result.startswith(quiet * 4 + loud))
        self.assertTrue(result.endswith(quiet * 24))
        self.assertEqual(segmenter.last_capture, {
            "duration_ms": 720, "preroll_ms": 80, "above_threshold_ms": 160,
            "trailing_quiet_ms": 480, "end_reason": "quiet",
        })

    def test_segmenter_reports_hard_length_limit(self):
        segmenter = Segmenter(rate=16000, threshold=350)
        loud = b"\x00\x10" * 320
        for _ in range(399):
            self.assertIsNone(segmenter.push(loud))
        self.assertEqual(len(segmenter.push(loud)), 640 * 400)
        self.assertEqual(segmenter.last_capture["end_reason"], "length-limit")

    def test_capture_levels_expose_saturation_without_samples(self):
        self.assertEqual(pcm_level(b"\x00\x80\xff\x7f\x00\x00"), {
            "peak_s16": 32768, "rms_s16": 26754.6, "saturated_samples": 2,
        })

    def test_speaker_trace_keeps_the_exact_written_pcm(self):
        writes = []
        class Speaker:
            latency = 0.012

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                pass

            def write(self, pcm):
                writes.append(pcm)
                return False

        sd = SimpleNamespace(RawOutputStream=lambda **_: Speaker(), PortAudioError=OSError)
        ticks = iter([10.0, 10.03, 10.08, 10.10])
        with TemporaryDirectory() as folder:
            archive = Path(folder) / "assistance.wav"
            trace = play_speaker_pcm(sd, 8, 48000, SPEECH, archive, clock=lambda: next(ticks))
            self.assertEqual(read_wav(archive), (SPEECH, 48000))
        self.assertEqual(writes, [SPEECH])
        self.assertEqual(trace["pcm_sha256"], hashlib.sha256(SPEECH).hexdigest())
        self.assertEqual(trace["frames"], 3200)
        self.assertEqual(trace["sample_rate_hz"], 48000)
        self.assertEqual(trace["portaudio_latency_ms"], 12)
        self.assertEqual(trace["write_elapsed_ms"], 50)
        self.assertEqual(trace["drain_elapsed_ms"], 20)
        self.assertFalse(trace["write_underflow_reported"])

    def test_speaker_driver_failure_preserves_submitted_buffer_evidence(self):
        def failed_device(**_):
            raise OSError("device busy")
        sd = SimpleNamespace(RawOutputStream=failed_device, PortAudioError=OSError)
        with self.assertRaises(PlaybackFailure) as caught:
            play_speaker_pcm(sd, 8, 48000, SPEECH)
        self.assertEqual(caught.exception.output["pcm_sha256"], hashlib.sha256(SPEECH).hexdigest())
        self.assertNotIn("write_start_monotonic", caught.exception.output)


if __name__ == "__main__":
    unittest.main()
