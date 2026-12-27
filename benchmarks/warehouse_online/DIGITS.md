# Dedicated digit reading across moving warehouse views

**Decision** Retain the digit classifier for simulation experiments. Hold automatic spoken identification. [Independent results](digit-results.json) show 54 additional correct complete IDs on exactly the same images, all on double-zero suffixes. The previous reader scored 27/204 and the new one 81/204 on those prints. Both scored 102/204 on the others. No previously correct full read was lost. Neither reader accepted a wrong full ID.

| Condition | Box crops / present | Correct suffix / crop | Prior full ID / present | New full ID / present | Exact spoken / encounters |
|---|---:|---:|---:|---:|---:|
| Front |128/136|128/128|87/136|121/136|2/8|
| −10° |46/136|32/46|21/136|28/136|0/8|
| +10° |64/136|51/64|21/136|34/136|0/8|
| All |238/408|211/238|129/408|183/408|2/24|

The classifier abstained on 27 eligible crops and accepted no wrong digit pair. All 714 blank or half-masked suffix checks abstained. No box crop reached OCR on 170 presence frames. First-position full reads improved from 54 to 85 of 180. Second-position reads improved from 75 to 98 of 228. Improve panel association at oblique views before further digit tuning.

### Spoken output

DD44 and VL41 passed only when second in the front condition, finishing 1341 and 1253 ms after first presence. Subsequent samples confirmed the same printed carton 84 and 79 ms later respectively. The other ten starts were interrupted. The four file-only references decoded as “Delta Delta 44”, “Victor Lima 41”, “November 2000” for NS00 and “CRCR00” for SS00. The last two fail the strict decoder. These are blind transcription results, not human listening judgments.

In quadD114 a single VL41 crossing generated two four-block fragments on tracks 4 and 6. Each fragment was about 80 ms. This counts as one failed encounter with two starts. The per-track retry limit cannot prevent a duplicate after fragmentation. The original capture and score retain the failure.

The [offline first-write guard](duplicate_guard.py) vetoed just the second VL41 start in [replay](duplicate-results.json). The replay matched all 12 original receipt hashes and retained 11 starts and 25 silent attempts, including one successful start after a silent attempt. It keys on session, sequence and printed ID. It would also suppress a distinct carton with the same print in that scope. Test a proper incident lifecycle before using it in a live consumer. It was not active in the scored runs.

## Experiment

The [prior repeated-character test](CLARITY_REPEAT.md) had both double-zero labels in the first position. This test uses four previously unused carton IDs, two with a double zero, one with another repeated digit and one with distinct digits. Each pair crosses in both orders in every condition. There are four independent prints and 24 encounters. These prints are now regression data.

| Carton yaw | Initial camera rig x (m) | Light RGB |
|---:|---:|---|
| 0° | −1.25 | 0.68, 0.68, 0.68 |
| −10° | −1.40 | 0.51, 0.57, 0.67 |
| +10° | −1.13 | 0.76, 0.66, 0.53 |

The rig moves at 0.32 m/s. Both cartons cross at 1 m/s in world +Y. The second crosses closer to the camera and remains in the scoring zone longer. First versus second therefore measures position and dwell time together. Yaw, range and lighting also vary together. These are combined conditions rather than independent estimates of each effect. The score uses the same fixed center zone within 1 m laterally, not physical overlap or a clearance decision.

Front RGB-D, LiDAR and three other RGB streams are captured at 10 Hz simulation time. Only the front sensors supply recognition pixels and supporting geometry. The prior adaptive PaddleOCR reader and the candidate are scored on identical detected box crops. The candidate also runs a dedicated suffix reader. It compares normalized strokes against templates of digits 0–9 generated at startup in DejaVu Sans Bold sizes 14–28. Cosine similarity must be at least 0.95 with a 0.025 margin over the runner-up. Those are uncalibrated matching thresholds, distinct from the existing minimum 0.95 OCR character confidence. This is a same-font simulation test. No claim about other fonts or real camera imagery follows.

The suffix can support an uncertain reading with two independently supported prefix crops. Confident invalid whole prints remain blocked. A conflicting template result vetoes the full ID. No previous frame supplies missing characters. Qwen checks carton class only. No commands are requested. A completed spoken ID requires exact blind Whisper Small decoding of the trimmed Microsoft David +6 phonetic WAV, continuous same-track print and pose evidence, freshness through the next observation after serial PCM drain and exactly one start for that encounter. Partial or silent attempts never pass. Windows monotonic bounds govern delivery age. WSL monotonic intervals measure processing. The acoustic path and Jetson are untested.

The first quadD004 attempt timed out during Gazebo teardown before the raw capture was persisted. Its excluded receipt SHA-256 was 34dab63f6af72a942704668470dfb508269e17748c124d6f4389803d53adf7bf. The scored series uses a bounded teardown fallback for the isolated child process and unchanged scene, inference and acceptance settings.

## Reproduction

Use the [previous test environment](CLARITY_REPEAT.md) with Matplotlib and Pillow available to Windows Python. Use a fresh writable copy of warehouse_online with local model assets and exclusive GPU and simulator access. Prepare the shared modules first. Keep images, WAVs, local model files and run folders private. The generated variant list is for the simulator and post-run scoring only.

```powershell
python -B prepare_repeat.py
python -B prepare_digits.py
python -B test_digit_reader.py
$cases = 'quadD004 quadD014 quadD024 quadD034 quadD104 quadD114 quadD124 quadD134 quadD204 quadD214 quadD224 quadD234'.Split(' ')
python -B digits/run.py @cases
python -B compare_recovery.py digits generate adaptive
python -B digits/listen.py $env:WHISPER_SMALL comparison @cases | Set-Content -Encoding ascii digits/final-decode.json
```

For retained runs skip acquisition. Verify the raw sensor sets and replay tracking in WSL with OpenCV and NumPy, then run the Windows score pass. The extra comparison clips provide file-only references. Baseline OCR for all 12 runs is separately recomputed by digit_review.py.

```bash
python3 -B digit_review.py track digits > digit-tracks.json
```

```powershell
python -B digit_pose.py digits
python -B digit_review.py score digits digit-tracks.json | Set-Content -Encoding ascii digit-local.json
python -B duplicate_guard.py digits
```

The duplicate replay checks the preserved VL41 regression specifically. A new acquisition can have different fragmentation and timings.
