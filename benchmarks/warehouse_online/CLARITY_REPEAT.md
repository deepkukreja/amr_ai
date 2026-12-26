# Repeated characters on moving warehouse cartons

**Simulation decision** Keep both OCR candidates and the voice change experimental. Repeated zeros still fail on new labels. Neither confidence nor freshness limits were loosened. No hardware, microphone, audible playback, remote delivery or motion was tested.

## Second frozen test

After scoring the first eight IDs, Engineering adjusted the split for narrow prefixes when four distinct connected components show a gap before the third glyph. Two numeric crops must agree. The [replay check](adaptive-regression.json) improved 90 to 108 correct reads on the same 128 box crops, recovering GI00 on 18/18. II00 remained unresolved. All 384 blank and partial masks were rejected. These were development examples by then.

The [next four unseen IDs](adaptive-results.json) all had repeated digits. Two also had repeated letters. On 68 pose-positive frames, the earlier published reader had 36 correct and the adaptive reader 37, with no wrong accepts. Two voices each passed all four file decodes. The single additional confident read did not give the robot enough evidence to complete a new announcement.

| ID | Reads / presence | Live result |
|---|---:|---|
| DT00 | 0/15 | Silent |
| GG11 | 18/19 | Golf Golf 11, finished at 1210 ms, confirmed 13 ms later |
| BB00 | 1/15 | Lost the print before the first audio block |
| VM77 | 18/19 | Victor Mike 77, finished at 1295 ms, confirmed 24 ms later |

Elapsed time starts at the first presence bound. The two labels ending in 00 both occupied the first position, so this small set cannot separate typography and viewing position. Next counterbalance position and scale, and compare a dedicated digit recognizer on held-out labels. Never infer the suffix from a previous carton.

## First frozen test

The [development regression](repeat-regression.json) recovered AA00 in 18/18 crops, compared with zero before. No wrong accepts in 96 crops or 288 blank and half-masked controls. On [eight unseen IDs](repeat-results.json) both readers accepted the same 90 correct crops from 136 pose-positive frames. Eight had no box crop. Neither accepted a wrong ID. The fixed crop missed every GI00 and II00. Their third glyph can begin left of the assumed 52% split. Cropping alone also cannot fix an uncertain letter prefix.

| ID group | Correct reads / visible frames | Starts | Same-carton finishes | Exact and timely |
|---|---:|---:|---:|---:|
| Ordinary |32/34|2|1|0|
| Repeated letters |32/34|2|1|1|
| Repeated digits |9/34|0|0|0|
| Both |17/34|1|1|0|

The matched file scores were 4/8 for Zira and 6/8 for David, with median durations 862 and 899 ms. David improved TI17 and GI00. Neither improvement reached live completion. HH57 was the only complete exact live ID. The decoder returned an ordinal for NN11 and the wrong words for SN58. TI17 and UU16 were interrupted after 740 and 960 ms. HI55 lost continuity. A silent delay control suppressed TI17 after replacement. In the forced-drop control NN11 recovered once on the right carton but still missed exact decoding.

Each completed output matched its independently synthesized comparison WAV and trim bounds. Re-rendering a different sequence in a separate synthesizer was not consistently byte-identical. The interrupted TI17 in the drop control had a one-sample trim difference from the paired reference. Its captured WAV matched its own receipt. No partial output received credit.

## Test design

From [the preceding experiment](CLARITY.md) the test retains the moving Gazebo scene, early RGB encoding, Qwen 3.5 2B class check, 0.95 minimum glyph confidence, 250 ms freshness requirement and silent retry budget. The three lighting and label recipes are reused. Four pairs include two targets in each group, with different positions in the pair. IDs were generated before the new reader and speech files were frozen. Only the scene generator and post-run scorer read the label list. These IDs are now regression data.

The new reader first tries the same two whole-panel crops. If recognition fails it requires two confident observations of the letter prefix within the same frame and agreement between two additional numeric crops. The fallback rejects conflicting confident digits. It never substitutes a zero for an O or carries an earlier print across frames. This targets a specific weakness in reading labels with two letters and two digits.

The voice comparison keeps the same phonetic words, digit grouping and +6 setting. The old worker uses Microsoft Zira Desktop and the new one Microsoft David Desktop. All 16 files were synthesized after the live runs. Whisper Small receives trimmed PCM without an ID prompt or a list of targets. Completed live clips are checked against regenerated files and matched by WAV hash and trim bounds. Simulated delivery requires the same track, pose-derived identity and fresh printed ID from the initiating frame through the sample following serial PCM completion. Partial streams count as failures. File transcripts cannot establish human intelligibility.

Each run records 35 exact front RGB, depth, LiDAR, left, right and rear sets. Only the front camera supplies recognition pixels. Sensor stamps are in simulation time. Age and serial output use Windows monotonic bounds. Processing intervals use WSL monotonic time. Controls replay the first pair separately and do not increase the number of independent IDs. Captures, WAVs and model weights stay local.

The first quadR24 attempt sent partial audio and recorded 35 rows but Gazebo timed out on shutdown before persisting the sensor files. Excluded from scoring for missing evidence. Local failed_shutdown_R24/receipt.json SHA-256 d76c1973111b248c74ba15397333bc2ee1b09a6e186cda83b2983bfe6f7b3da2. The remaining series resumed at quadR24 on unchanged sources.

## Reproduction

Use a disposable copy of warehouse_online with [the prior setup](CLARITY.md), both Windows voices and a single reserved simulator and GPU slot. Prepare fast_clarity following the prior instructions. The regression check needs prior quadP14, quadP24 and quadP34 captures under fast_clarity. The paired comparison needs only its source files. Keep diagnostic output local.

```powershell
python -B prepare_repeat.py
python -B test_repeat_gate.py
python -B repeat_regression.py fast_clarity repeats
python -B repeats/run.py quadR14 quadR24 quadR34 quadR44 quadRhold4 quadRdrop4
python -B compare_recovery.py repeats generate fast_clarity
python -B repeats/listen.py $env:WHISPER_SMALL comparison quadR14 quadR24 quadR34 quadR44 quadRhold4 quadRdrop4 | Set-Content -Encoding ascii repeats/final-decode.json
```

Recheck existing files by running the tracker pass in WSL with NumPy and OpenCV. Use Windows for the score pass. The verifier checks the recorded Qwen crop and model result without issuing new inference requests.

```bash
python3 -B repeat_review.py track repeats > repeat-tracks.json
```

```powershell
python -B repeat_review.py score repeats repeat-tracks.json | Set-Content -Encoding ascii repeat-local.json
```

For the second test use the adaptive directory populated by prepare_repeat.py. Run in a separate slot after completing the first test.

```powershell
python -B repeat_regression.py repeats adaptive
python -B adaptive/run.py quadS14 quadS24
python -B compare_recovery.py adaptive generate fast_clarity
python -B adaptive/listen.py $env:WHISPER_SMALL comparison quadS14 quadS24 | Set-Content -Encoding ascii adaptive/final-decode.json
```

```bash
python3 -B repeat_review.py track adaptive > adaptive-tracks.json
```

```powershell
python -B repeat_review.py score adaptive adaptive-tracks.json | Set-Content -Encoding ascii adaptive-local.json
```
