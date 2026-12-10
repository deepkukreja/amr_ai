# Hands-free speech bench

Someone nearby can say “Hello” or “Namaste”, hear a short acknowledgement, then ask one question within six seconds. The runner waits for the acknowledgement to finish before opening the follow-up window. It returns to greeting detection after a question or timeout. The inherited status handler supplies the answer from one pinned warehouse snapshot. An unavailable snapshot returns an unknown answer. Empty transcriptions during the follow-up receive a repeat prompt. A drive-like utterance uses the existing status-question guidance.

The foreground runner uses short microphone buffers and closes its input stream for recognition and speech output. It also drops the first 400 ms of input after output playback. The bench recognizes standalone greeting words and rejects greetings embedded in ordinary longer phrases. A single microphone cannot distinguish an addressed greeting from an identical nearby bystander greeting. The physical validation needs both conditions.

The independently timed assistance event carries the recorded incident ID, mission ID, goal ID, site, source hash and observation clocks. The guarded action reason and the supervisor health reason are separate fields. The event goes to one local JSONL sink and one spoken announcement. Historical or repeat deliveries are suppressed. Speaker failure is logged separately from successful output. The bench uses local files and standard I/O and has no motion client or robot connection.

## Saved-input verification

Use the pinned [quiet nominal and frozen timing-baseline records](https://github.com/deepkukreja/robot-buildworks-simulation/tree/34f16988018bcb53ca14f45f0da636c1d8b1f194/docs/evidence/indoor_milestone). Keep input audio, models, generated WAVs and receipts outside Git. Use Python 3.11 with Whisper and CPU PyTorch, Node 22.12 or newer, FFmpeg, and a local eSpeak NG binary or the prepared WSL eSpeak package directory. The runner uses the existing multilingual Whisper checkpoint. It forces English vocabulary for the short greeting probe, then uses automatic language detection for the follow-up.

Place these mono PCM16 files in the input directory:

| Filenames | Provenance |
| --- | --- |
| `hello.wav`, `namaste.wav`, `bystander.wav` | eSpeak NG at 145 words/min. “Hello.” and “I said hello to Mia yesterday.” use `en-us`. “नमस्ते।” uses `hi`. Convert to 16 kHz mono PCM16. |
| `en-destination.wav`, `hi-stop.wav`, `hinglish-recent.wav`, `movement-control.wav` | The four [prior offline evaluation WAVs](offline-speech-replay.md). |
| `silence.wav`, `room-noise.wav` | One second at 16 kHz mono PCM16. The silence control has all samples set to zero. The synthetic low-level noise uses a uniform integer distribution from −55 to 55 with Python random seed 92. |

From `perception-console/` run the following command with local paths. The output directory must be new.

```sh
OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 python -B benchmarks/hands_free_bench.py \
  "$nominal" "$frozen" --model "$small_pt" --wav-dir "$input_wavs" --output "$new_output"
python -B benchmarks/check_hands_free_receipt.py "$new_output" "$nominal" "$frozen"
python -B -m unittest discover -s tests -p test_hands_free_bench.py
```

The Windows bench used FFmpeg via `--ffmpeg <absolute path>` and eSpeak NG via
`--wsl-espeak-root /mnt/c/Users/deepk/OneDrive/Documents/ChatGPT/amr/work/offline-speech-replay/espeak/root`.
The file-only run saves synthesized output WAVs, an audio receipt and an operator-event receipt. It records detected transcripts and utterance handling. It does not assert playback was heard. The clock for timing conversation windows is injected in this mode.

### Windows file-only result

The Small checkpoint recognized “Hello.” and “Namaste.” and rendered English and Hindi acknowledgements. “Where are you going?” produced “I'm headed to Storage.” and returned “My destination is unknown.” when the selected state was marked unavailable.

| Control | Observed result |
| --- | --- |
| Silence and synthetic low-level noise | Both rejected before recognition |
| Bystander phrase | Transcribed “I said hello to me yesterday.” with no acknowledgement |
| Rendered acknowledgement played into the test input | Suppressed during the playback tail before recognition |
| Hindi stop question | Transcribed “I'm your lucky.” and returned query guidance |
| Hinglish recent event question | Transcribed “I'll be recently. YAHOOAH!” and returned query guidance |
| Movement phrase | Transcribed “Go to storage.” and returned query guidance |

The assistance trial delivered one event and rendered “Operator assistance needed. The mission to Storage is interrupted. The supervisor reports stale LiDAR.” The receipt preserved the run and goal identities, independent action reason `SCAN_OCCLUSION_STALE`, supervisor health `SCAN_STALE` and separate clock fields. A historical delivery and a repeat sent neither a new event nor a new announcement. The verifier checked 14 saved case dispositions, 11 rendered WAVs, one operator event and zero Python network attempts. There were zero motion or goal requests from the replay-only bench. The device path still needs a hands-free trial with a willing speaker.

## Physical microphone and speaker check

With a consenting participant at the bench, list the available audio endpoints with `python -m sounddevice`. Choose the intended microphone and speaker indexes. Use the same source files and checkpoint as above. Replace `--wav-dir "$input_wavs"` with the following flags and use a fresh output directory:

```sh
--consenting-live-bench --input-device <input-index> --output-device <output-index>
```

The process announces “Bench armed” in the terminal. From the intended operating distance, say “Hello,” wait for the acknowledgement, then say “Where are you going?” A listener should hear “I’m headed to Storage.” Check both greetings and the available Hindi/Hinglish phrases. Repeat with background voices and observe the speaker’s own output. Record room conditions, device names, clip and response evidence, and an independent listener judgement. Use `--distance-m` and `--room-noise` to annotate the local receipt. The receipt distinguishes host speaker write time from listener-observed audible onset. The microphone buffer is ephemeral.

The Windows device format probe accepted 48 kHz mono PCM16 for the AMD Microphone Array (WASAPI index 9) and Realtek speaker (WASAPI index 8). Those indexes describe this host. The probe checked format availability. A willing participant and an independent listening check are still needed to establish actual microphone capture and audible playback.

Run a separate quiet trial with `--assist-after 10`, keep the microphone area quiet, and leave the terminal controls untouched. Expect one audible assistance request and one JSONL event with the interrupted run’s identity. Press Ctrl+C to stop the local bench. See the saved and unit tests for replay-history and duplicate delivery controls.

## Physical audio diagnosis

The first physical receipt recorded the assistance incident on Realtek WASAPI output 8 at 48 kHz. The listener reported stutter. The receipt recorded the time the host called the speaker write and did not include its PCM or a recording of the acoustic output. A later retry logged a recognized greeting and a spoken guidance response after the status question was misheard.

The device-free diagnostic reproduced the cached 16 kHz PCM byte for byte. Native eSpeak at 22.05 kHz, the cached 16 kHz PCM, and the 48 kHz speaker-rate reconstruction all had a quiet interval of 310 ms beginning near 1.44 s and another of 300 ms beginning near 3.61 s. This used 10 ms windows with peak below 104 on the signed 16-bit scale. All three lasted about 6.492 s. Round-trip 48 to 16 kHz sample correlation was 0.999999993 over the common frames. The intervals were already present before resampling. The audible result remains to be compared with the reconstructed file.

```sh
python -B benchmarks/diagnose_assistance_audio.py "$live_receipt_dir" "$saved_receipt_dir" "$new_diagnostic_dir"
```

For the original run, pass the local `outputs/milestone_integration/owner-review/hands-free-physical-1` and `work/hands-free-bench/saved-verified` directories. The command accepts the same `--ffmpeg` and `--wsl-espeak-root` options as the bench. It saves the reconstructed 48 kHz WAV and an analysis receipt. It opens no physical audio streams.

For a later consenting quiet retry, use the physical command above with output 8 and append `--assist-after 10 --save-output-wavs`. This saves the exact synthesized PCM buffer submitted to the speaker. It also logs its hash, sample rate and frame count, PortAudio latency and write-underflow flag, host timing through stream open, write and drain, and any playback error. These are host-side observations. The blocking write flag has the scope of the PortAudio call and alone cannot establish smooth acoustic output. The retry stores synthesized output only. Microphone diagnostics record PCM peak, RMS and saturation counts, segmentation and padding lengths, overflow, cutoff reason and the remaining follow-up window. They retain no microphone samples and do not change recognition or intent matching.

Match the submitted buffer hash with the diagnostic reference, then listen to that exact WAV in an independent local player and compare it with the bench playback at the same speaker and volume. Have the listener mark the times where it sounds interrupted. With separate consent, record the speaker from a second device in a quiet trial so extra gaps can be aligned to the input waveform. If both versions sound the same, the waveform and synthesizer cadence are the next comparison. Extra interruptions in the bench output call for a device and stream trace. The previous receipt alone cannot classify the audible stutter.
