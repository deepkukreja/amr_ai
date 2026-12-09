# Offline speech replay evaluation

This benchmark reads the recorded warehouse context through the normal loopback behavior bridge and calls the same status-question handler as the operator page. Each fixture pins a specific replay event. The typed reference checks the expected language and answer text. WAV mode submits the actual transcript to that same record and compares the resulting language and text with the typed answer.

## Replay inputs and baseline

Use `quiet-nominal/integration.json` and `quiet-timing-baseline/integration.json` from the same [indoor milestone evidence directory](https://github.com/deepkukreja/robot-buildworks-simulation/tree/34f16988018bcb53ca14f45f0da636c1d8b1f194/docs/evidence/indoor_milestone). From `perception-console/` run:

```sh
node benchmarks/check-offline-speech.mjs --typed "$nominal" "$frozen"
```

| Local WAV filename | Spoken fixture text | Replay checkpoint |
| --- | --- | --- |
| `en-destination.wav` | Where are you going? | Nominal goal accepted |
| `hi-stop.wav` | आप क्यों रुके? | Frozen-scan mission interrupted |
| `hinglish-recent.wav` | Abhi recently kya hua? | Scan input restored |
| `movement-control.wav` | Go to Storage. | Nominal goal accepted |

The movement control expects query guidance. The evaluator's only bridge request reads `/api/v1/behavior-replay`. Its request audit counts unexpected loopback requests. The evaluation runs on saved records without a ROS graph.

## Local WAV run

Use approved local recordings or synthetic speech for the four listed phrases. Store them in one local folder as 16 kHz mono PCM16 WAV, up to 20 seconds per clip. Keep the WAVs and checkpoint out of the repository.

Use Python 3.11 with `openai-whisper==20250625`, CPU PyTorch and FFmpeg on the local path. Supply an existing, trusted multilingual OpenAI Whisper checkpoint file such as `base.pt`. The runner requires the actual local file path and starts Whisper on CPU. It loads once, detects language for each WAV and transcribes in the spoken language. Set `RBW_SPEECH_PYTHON` to the interpreter path if needed. [OpenAI Whisper](https://github.com/openai/whisper)

```sh
node benchmarks/check-offline-speech.mjs --wav "$nominal" "$frozen" "$wav_folder" "$checkpoint"
```

The JSON receipt includes replay input hashes, the raw transcript, detected language, language-and-reply match, audio hash, and latency per clip. Model load time and per-clip transcription time are separate host wall times. Transcription time includes decoding the local WAV. An unsupported script or phrasing can fail parity even when the transcript is intelligible. The benchmark returns a failing exit code for a reference or transcription mismatch and retains the receipt on stdout.

## Host coverage

The Windows x64 host passed all four typed references on the pinned Gazebo runs. The movement control returned query guidance. The receipt contained one replay GET and zero motion requests. The installed Whisper runtime was present, and the local multilingual checkpoint and WAV fixtures were unavailable. Transcripts, ASR answer parity and inference latency remain unmeasured. Typed mode records those fields as unknown.
