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

## Synthetic WAV generation

This run used eSpeak NG 1.51 (Ubuntu Noble package `1.51+dfsg-12build1`) at 145 words per minute. English clips used `en-us`, the Hindi clip used `hi`, and the Hinglish SSML used `hi` with an English voice switch for “recently”. FFmpeg 8.1.2 converted each output to 16 kHz mono PCM16. Each clip was checked for duration, format and nonzero samples. [eSpeak NG voice markup](https://github.com/espeak-ng/espeak-ng/blob/master/docs/markup.md)

```sh
synthesize() {
  clip="$1"
  shift
  espeak-ng -b 1 -s 145 -w "$clip.raw.wav" "$@"
  ffmpeg -v error -i "$clip.raw.wav" -ac 1 -ar 16000 -c:a pcm_s16le "$clip.wav"
}
synthesize en-destination -v en-us 'Where are you going?'
synthesize hi-stop -v hi 'आप क्यों रुके?'
synthesize hinglish-recent -v hi -m '<speak>अभी <voice xml:lang="en-us">recently</voice> क्या हुआ?</speak>'
synthesize movement-control -v en-us 'Go to Storage.'
```

## Measured host run

The pinned nominal and frozen Gazebo records passed all four typed references. Both WAV runs used identical audio and replay source hashes, automatic language detection, local OpenAI Whisper 20250625 and PyTorch 2.13.0 CPU on Windows x64 (AMD Ryzen 7 7840HS, `OMP_NUM_THREADS=4`, `MKL_NUM_THREADS=4`). Both checkpoints matched the official SHA-256 values.

- Base `ed3a0b6b1c0edf879ad9b11b1af5a0e6ab5db9205f891f668f8b0e6c6326e34e`
- Small `9ecf779972d90ba49c06d968637d720dd632c55bbf19d441fb42bf17a411e794`

| Fixture | Base transcript and language | Base time | Small transcript and language | Small time | Typed reply match in both |
| --- | --- | ---: | --- | ---: | --- |
| English destination | Where are you going? (English) | 2.974 s | Where are you going? (English) | 9.183 s | Yes |
| Hindi stop | あ、今日のケーキ (Japanese) | 2.275 s | I'm your lucky. (English) | 7.055 s | No |
| Hinglish recent event | of the recently Yahoo! (English) | 2.165 s | I'll be recently. YAHOOAH! (English) | 7.434 s | No |
| Movement control | Go Test Orage! (English) | 2.184 s | Go to storage. (English) | 6.876 s | Yes, query guidance |

Model load took 1.270 s for Base and 3.642 s for Small. Full evaluator wall time was 25.172 s and 40.152 s respectively, including Python startup and checkpoint hashing. Both models matched one of three status answers. The Hindi and Hinglish clips produced query guidance. Small correctly transcribed the movement request and the reply was query guidance. Base misheard the same request and also returned guidance. Each run observed one replay GET and zero motion requests. Both strict parity gates exited 1. These measurements cover the four synthetic clips on this Windows CPU host.
