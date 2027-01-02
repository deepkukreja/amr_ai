# Carton spelling and continuity on moving views

## Decision

Retain the candidate in simulation. Automatic spoken ID release stays on hold. [Matched results](clear-comparison.json) include twelve ordinary encounters per version. All sixteen Gazebo processes exited cleanly and the read-only consumers recorded zero motion requests.

| Ordinary encounters | Previous | Candidate |
|---|---:|---:|
| Passed every check | 1 | 4 |
| Interrupted after starting | 6 | 4 |
| Never started | 5 | 4 |
| Median first block among starts | 551 ms | 476 ms |
| Intervals exceeding the freshness limit | 15 | 21 |

The previous reader recognized 165/204 present samples on the candidate inputs. The new reader recognized 166/204 without a wrong ID or loss of a prior correct sample. HY00 rose from 94 to 95 of 102 and had one uninterrupted readable segment per crossing. VJ00 stayed at 71/102, with eight breaks between readable segments. The historical recovery did not carry over to every new label. Startup priming finished 38 and 111 ms late for the first two ordinary runs. The first live query median fell from 529 to 286 ms, but stale intervals increased.

All four ordinary passes were HY00. Whisper Small decoded the completed file as “Hotel, Yankee 00.”. Repeated completions used the same waveform. Times in milliseconds are from first presence except for the final column, which is the interval after completion until the next confirming sample.

| Run | First block | Completion | Confirmation |
|---|---:|---:|---:|
| quadN24 |392|1416|3.6|
| quadN34 |606|1629|27.8|
| quadN44 |428|1454|5.7|
| quadN54 |441|1465|62.5|

During forced replacement, HY00 stayed silent and VJ00 completed in 1,458 ms with a matching observation 79 ms later. Its transcript was “Victor, Juliet 00.”. No ordinary VJ00 announcement finished. The split control recorded no duplicate starts. The baseline reached the duplicate guard twice, while the candidate lost evidence before a restart could reach that guard. This test does not demonstrate a new candidate veto. Keep the existing guard. The next failure to address is intermittent VJ00 recognition without weakening expiry.

## Fixed regressions

[The archived image audit](clear-history.json) identifies the exact 24 observations by case, filename and image digest. On the original 961 crops the reader recovered one QP00, eight UI00, six NS00 and nine SS00 observations. Correct reads increased from 836 to 876. All 836 previously correct crops stayed correct, and none produced a wrong ID. [Synthetic format controls](clear-controls.json) also showed no incorrect accepts. These observations are development data.

Robot Engineering added a sharper template comparison for low-margin characters. It requires agreement on the winner and retains the similarity and separation checks. The measured width of the second letter and relative component widths select two line layouts before decoding. The OCR conflict veto still applies. These are same-font simulation tests.

Robot Intelligence separated the first two spelling words with a 60 ms pause at David +6. Each request uses a new synthesizer. In [six independent file renders](clear-voice.json), both request orders produced identical bytes per label. Whisper Small returned “Tango, Papa 00.” and “Whiskey Quebec 00.”. Speech durations were 981 and 1,009 ms. The decoder was unchanged. This is a file test without a human listener.

## Moving test

Two new double-zero labels were drawn without replacement after excluding prior variants. The fixture was pinned separately from the OCR and voice work. Six ordinary runs swap order across front and ±10° views. The split and replacement controls are separate. Each run records 35 sets at 10 Hz in simulation time with four RGB cameras, front depth and LiDAR. The candidate ran first, then the previous version, in separate Gazebo processes. This is a matched fixture comparison with two distinct IDs. Hardware load, lighting, range and view can affect the result.

The candidate also primed Qwen 3.5 2B with a random image during the simulator's five-frame startup. No sensor data or ID enters this request. Its response is discarded. The receipt retains the lead time before the first live submission, including negative values when priming ran late. All measured speech delays start at the first sensor receipt bound for the carton, so queueing counts. Model loading is separate. The comparison cannot isolate the effect of each change.

The [candidate audit](clear-results.json) replays the previous reader and tracker on the exact new sensor bytes. The [baseline audit](base-results.json) independently scores the previous system running live. An interruption means a stream emitted at least one block and stopped before complete delivery. Silence counts as a separate failure. Full credit also requires fresh matching print, pose and track through the sample after serial completion, exact blind decoding, matching regenerated audio and clean simulator exit. The 250 ms limit and single-start guard are unchanged. All output uses WAV files and a paced null sink.

## Repeat procedure

Use a private copy with the [previous setup](STEADY.md), completing the preparers through prepare_steady.py. Keep the simulator and GPU exclusive. From warehouse_online in Windows PowerShell, run the following. The archived crop check needs the original retained folders. The voice check must run before the live cases so a second pass cannot reuse files.

```powershell
python -B prepare_clear.py
python -B steady_controls.py clear_blind --historical
python -B steady_controls.py clear_blind
python -B clear_voice_check.py clear_blind
python -B clear_blind/listen.py $env:WHISPER_SMALL voice_check | Set-Content -Encoding ascii voice-decode.json
python -B clear_voice_check.py clear_blind voice-decode.json
$cases = 'quadN04 quadN14 quadN24 quadN34 quadN44 quadN54 quadNsplit4 quadNhold4'.Split(' ')
foreach ($lane in 'clear_blind','clear_base') {
    python -B "$lane/run.py" @cases
    if ($LASTEXITCODE) { throw "Capture failed" }
}
```

For retained evidence skip acquisition. In WSL, replay from the same directory with NumPy and OpenCV.

```bash
set -e
python3 -B steady_review.py track clear_blind > clear-track.json
python3 -B steady_review.py prior clear_blind > clear-prior.json
python3 -B steady_review.py track clear_base > base-track.json
```

In Windows, use the local Whisper Small checkpoint and run with assertions enabled.

```powershell
python -B clear_blind/listen.py $env:WHISPER_SMALL @cases | Set-Content -Encoding ascii clear-decode.json
python -B clear_base/listen.py $env:WHISPER_SMALL @cases | Set-Content -Encoding ascii base-decode.json
python -B steady_review.py score clear_blind clear-track.json clear-decode.json clear-prior.json | Set-Content -Encoding ascii new-local.json
python -B steady_review.py score clear_base base-track.json base-decode.json | Set-Content -Encoding ascii old-local.json
python -B clear_compare.py old-local.json new-local.json
```
