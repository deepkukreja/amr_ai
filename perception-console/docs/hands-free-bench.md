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

## English physical retest candidate

The final diagnostic recognized “Hello.” The microphone formed a 1,260 ms segment for the status question with 3,578 ms left in the follow-up window. The signed 16-bit peak was 8,467, the RMS was 1,336 and zero samples clipped. Automatic Whisper language selection reported Russian and the status worker returned guidance. The saved acknowledgement and guidance WAVs matched the raw PCM hashes, frame counts and 48 kHz rates in the live receipt. Both speaker writes reported zero underflow. The listener had reported stutter in the earlier acknowledgement and help alert. The acoustic playback quality and reliable physical status answer remain open. That session retained only synthesized output WAVs.

The repeatable language comparison used the same pinned synthetic inputs and multilingual Small checkpoint for both policies. Host times are per-clip Whisper decoding on Windows CPU with four threads. A forced decoder reports the selected language. Parity compares the reply text and language with the typed reference.

| Fixture | Automatic | Session candidate | Typed reply parity |
| --- | --- | --- | --- |
| English destination | `en`, “Where are you going?”, 7,297 ms | `en`, “Where are you going?”, 3,625 ms | Both matched |
| Hindi stop | `en`, “I'm your lucky.”, 6,469 ms | `hi`, “यो रुके”, 3,703 ms | Both missed |
| Hinglish recent event | `en`, “I'll be recently. YAHOOAH!”, 6,781 ms | `en`, same transcript, 3,719 ms | Both missed |
| English movement phrase | `en`, “Go to storage.”, 6,937 ms | `en`, same transcript, 3,703 ms | Both returned query guidance |

The extra Hindi decode of the Hinglish clip reported “अभी रीसेंट्टी याखुवा” in 4,859 ms and missed the typed reply. `--english-follow-up` chooses English for the one question after an acknowledged “Hello”. A “Namaste” session still uses automatic detection. The existing exact status matching handles the transcript in both modes. The optional Windows voice synthesizes English to a local WAV and passes the PCM through the existing speaker path. Hindi and Hinglish output use eSpeak NG. The flags are independently selectable for physical diagnosis.

With the same English phrases and 48 kHz mono PCM path, eSpeak's acknowledgement had a 310 ms interior quiet interval and the alert had intervals of 310 and 300 ms. Plain Microsoft Zira had pauses of 830 ms and 850/850 ms, respectively. The candidate uses Microsoft's local voice with explicit 200 ms sentence breaks, producing a measured 180 ms interval in the acknowledgement and two 180 ms intervals in the alert. The destination reply had no interior quiet interval of 60 ms or longer. Measurements use 10 ms windows with peak below 104 on the signed 16-bit scale. Device-free Whisper decoding of all three candidate WAVs recovered the words of the acknowledgement, Storage answer and full assistance alert. A listener still needs to judge the sound on the physical speaker. [Microsoft SAPI silence markup](https://learn.microsoft.com/en-us/previous-versions/windows/desktop/ee431815%28v%3Dvs.85%29)

From `perception-console/` on the Windows bench, reuse the pinned sources and fixtures. This comparison opens no audio devices.

```powershell
$amr = 'C:/Users/deepk/OneDrive/Documents/ChatGPT/amr'
$evidence = "$amr/outputs/milestone_integration/publish/docs/evidence/indoor_milestone"
$nominal = "$evidence/quiet-nominal/integration.json"
$frozen = "$evidence/quiet-timing-baseline/integration.json"
$py = "$env:LOCALAPPDATA/Programs/Python/Python311/python.exe"
$small = "$amr/work/offline-speech-replay/small.pt"
$fixtures = "$amr/work/hands-free-bench/fixtures"
$ffmpeg = (Get-ChildItem "$env:LOCALAPPDATA/Microsoft/WinGet/Packages" -Filter ffmpeg.exe -Recurse | Select-Object -First 1).FullName
$espeak = '/mnt/c/Users/deepk/OneDrive/Documents/ChatGPT/amr/work/offline-speech-replay/espeak/root'
$voice = 'Microsoft Zira Desktop - English (United States)'
$env:OMP_NUM_THREADS = '4'
$env:MKL_NUM_THREADS = '4'
& $py -B benchmarks/compare_speech_language.py $nominal $frozen $small $fixtures
$saved = "$amr/work/hands-free-audio-diagnosis/saved-$(Get-Date -Format yyyyMMdd-HHmmss)"
& $py -B benchmarks/hands_free_bench.py $nominal $frozen --model $small --output $saved --ffmpeg $ffmpeg --wsl-espeak-root $espeak --wav-dir $fixtures --english-follow-up --windows-english-voice $voice
& $py -B benchmarks/check_hands_free_receipt.py $saved $nominal $frozen
```

Integration can use the following on the same host with a consenting speaker and listener. Wait for the acknowledgement to finish, then ask “Where are you going?” and record the actual reply and whether playback sounds smooth. The expected reply is “I'm headed to Storage.” Press Ctrl+C after the answer. In the second run, keep the mic area quiet until the robot speaks on its own. Verify one audible alert and one matching operator event, and compare the submitted WAV in an independent player at the same volume and device if playback still sounds interrupted. Stop each process with Ctrl+C. The 48 kHz format comes from the selected WASAPI endpoints.

```powershell
$test = "$amr/outputs/milestone_integration/owner-review/hands-free-candidate-$(Get-Date -Format yyyyMMdd-HHmmss)"
$common = @('--model', $small, '--ffmpeg', $ffmpeg, '--wsl-espeak-root', $espeak, '--english-follow-up', '--windows-english-voice', $voice, '--consenting-live-bench', '--input-device', '9', '--output-device', '8', '--threshold', '180', '--save-output-wavs')
& $py -B benchmarks/hands_free_bench.py $nominal $frozen @common --output "$test-dialogue"
& $py -B benchmarks/hands_free_bench.py $nominal $frozen @common --output "$test-assistance" --assist-after 10
```

## Windows default output and follow-up capture retest

The two subsequent WASAPI runs used the English hint. At threshold 180 the follow-up decoded “going” from a 980 ms segment with 400 ms above threshold. At threshold 100 it decoded “You're going” from a 1,180 ms segment with 580 ms above threshold. Both had 100 ms of pre-roll, zero clipping, and more than 3.7 seconds left in the follow-up window. An idle capture in the second run recognized “Where are you going?” and stayed silent. The receipts contain no microphone WAVs, so they cannot establish what the segmenter discarded before each trigger.

The participant reported that the second run's Zira alert was still unintelligibly stuttery. The archived speaker PCM matched its receipt and the PortAudio call reported no underflow. Integration later submitted that run's exact archived acknowledgement file directly to synchronous Windows PlaySound, and the participant heard it clearly. The bench can now use that Windows route for all messages. The Windows default output chosen in Settings receives a 48 kHz mono PCM16 WAV. The bench keeps the input stream closed until the playback call returns and applies the same 400 ms playback tail afterwards. The native receipt records the submitted PCM and WAV hashes, sample count and elapsed call time. It has no PortAudio output index or underflow metric. The explicit PortAudio output path remains available with `--output-device`. [Windows playback API](https://docs.python.org/3.11/library/winsound.html)

`--follow-up-preroll-ms 400` keeps up to 400 ms of sub-threshold samples immediately before a follow-up trigger, after the playback tail. The greeting still uses 100 ms. The longer buffer cannot trigger a segment on its own and is capped back to the greeting window after a follow-up expires. Recognition still routes through the exact status match. The runner discards microphone samples after use and records numerical capture diagnostics.

For a device-free test, scale the first 360 ms of `en-destination.wav` by 0.018 and the remaining samples by 0.12, rounding to PCM16. Add 400 ms of leading silence and one second of trailing silence. With threshold 100, both captures had 600 ms above threshold. The 100 ms setting returned “Are you going?” and query guidance in 4,438 ms of Whisper decoding. The 400 ms setting returned “Where are you going?” and the typed reference “I'm headed to Storage.” in 3,828 ms. This synthetic test isolates the effect of retaining a soft start. Live recognition and native speaker clarity still require a fresh trial.

On the Windows bench, reuse the PowerShell paths and pinned inputs above. Set the intended speaker as the Windows default output before running. In the dialogue run, say “Hello”, let the acknowledgement finish, pause briefly past the 400 ms playback tail and ask “Where are you going?” In the assistance run, leave the microphone area quiet until the alert. Record the words actually heard and whether playback sounded clear. Verify one event with the incident ID in the assistance announcement. Each process is foreground and stops with Ctrl+C.

```powershell
$test = "$amr/outputs/milestone_integration/owner-review/hands-free-native-$(Get-Date -Format yyyyMMdd-HHmmss)"
$common = @('--model', $small, '--ffmpeg', $ffmpeg, '--wsl-espeak-root', $espeak, '--english-follow-up', '--windows-english-voice', $voice, '--consenting-live-bench', '--input-device', '9', '--windows-native-playback', '--threshold', '100', '--follow-up-preroll-ms', '400', '--save-output-wavs')
& $py -B benchmarks/hands_free_bench.py $nominal $frozen @common --output "$test-dialogue"
& $py -B benchmarks/hands_free_bench.py $nominal $frozen @common --output "$test-assistance" --assist-after 10
```

### Recorded English destination question

Integration's first native Windows trial yielded a clear acknowledgement and one clear assistance alert. The follow-up decoded “Going.” and received guidance. In a separate dialogue trial, after the participant paused for a two-count, the in-window Whisper result was “We are you going?” An exact “Where are you going?” decoded later while idle and stayed silent.

With `--english-follow-up`, the bench maps only the recorded question “We are you going?” to “Where are you going?” during the one acknowledged English follow-up. The raw transcript stays in the receipt alongside an `intent_normalization` entry for the status query. “Going.”, “We are going.” and “Go to storage.” still receive query guidance. The nine-case device-free replay against the pinned warehouse worker returned “I'm headed to Storage.” for the recorded substitution with fresh state and “My destination is unknown.” with stale state. Idle cases stayed silent. The dialogue regression emitted zero assistance events and zero motion or goal requests.

For the remaining independent physical check, use the native dialogue command above with a fresh output directory and repeat the two-count. Check the actual question transcript, optional normalization row, and the audible Storage answer against the nominal source. The help alert already passed its listener check in the previous Windows-native trial.
