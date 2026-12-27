# Angled carton panels and spoken IDs

## First blind series

[Per-run results and blind audio scores](angle-results.json). Full ID recovery on the angled views rose from 64 to 235 correct frames out of 272. No previously correct reads were lost and no wrong ID was accepted. Sensor support, occupancy and range agreed with the old tracker. All 300 positive panel crops passed a separate replay check. Changing depth by 0.5 m, marking ambiguity, adding a second surface or reducing support rejected all 1,200 corresponding negatives.

| View | Old → new crops | Old → new correct IDs | Present frames | Starts | Strict finishes | Exact and timely |
|---|---:|---:|---:|---:|---:|---:|
| −10° |46 → 116|35 → 116|136|3|1|0/8|
| +10° |49 → 120|29 → 119|136|5|2|1/8|
| Front |64 → 64|62 → 62|68|3|1|0/4|

The two double-zero prints improved from 56 to 143 correct reads on 166 presence frames. In file-only tests both new clips yielded the intended numeric suffix. Neither full identifier decoded correctly. The prior QP00 and PD00 clips decoded as “Quidditch Pop is 00” and “Hoppadeltaserozero”. The new ones yielded “QuibikPOP with double zero” and “Hoppe Delta 00”. The first live QP00 completion had a different WAV hash from the separate synthesis, with identical trim bounds and the same failed transcript. The audit checks the original file against its receipt and denies full credit to mismatched re-renders.

Seven of eleven starts were interrupted. Four finished with the same carton still present. Only AX14 decoded exactly. FQ44 finished twice on separate crossings and was heard as “FoxRocket 44”. There were 60 intervals where prior evidence aged beyond the limit before the next observation arrived. This does not identify the cause of each interruption.

In the separate live reset control AX14 sent 27 blocks on track 5 before interruption. The attempt on track 6 reached the guard about 948 ms after the first start and sent zero blocks. No encounter had two starts. This prevents a restart after partial output. It cannot complete the interrupted message.

## Fresh double-zero follow-up

[Two additional angled runs](zero-results.json) yielded 23 correct reads in 68 present frames and no incorrect accepts. The prior tracker on those frames produced six correct reads and one wrong read. UI00 accounted for 21/34 correct reads and SI00 for 2/34. All six attempted responses stopped before the first block, three after track loss and three on changed or unreadable print. None of four encounters delivered an ID.

Blind transcription of separately rendered files recovered both full IDs at David +4 and only UI00 at +6. The slower clips lasted 1,167 ms for UI00 and 1,099 ms for SI00. Even with immediate decisions, neither fitted the available evidence. For each consecutive group of equal nonempty print and track in receipt frames, subtract the first row's due time and age from the last due time plus the full 250 ms allowance. The longest such upper bounds for UI00 were 819 and 890 ms in Z14 and Z24. SI00 had at most 144 ms in Z14 and no read in Z24. Earlier invalidation can shorten those windows further.

Keep the association improvement and duplicate guard for simulation. Hold automatic spoken ID release until continuous fresh identification and complete intelligible delivery pass together. Preserve the expiry and replacement rules.

## Frozen experiment

The [prior simulation](DIGITS.md) exposed three problems. Angled cartons often had no crop, the same physical carton could speak again after a track split, and double-zero clips were difficult to transcribe. This experiment keeps the four-camera load, front RGB-D and scan geometry, dedicated suffix classifier, confidence gates, 250 ms expiry, Qwen 3.5 2B class check and 20 ms PCM block checks.

* For a slanted panel the detector fits inverse depth across image columns. It requires one supported surface and checks the plane against measured range before interpreting the visual residuals. It never modifies sensor depth or clearance.
* The first-write guard runs under the observation lock. Its key is session, sequence and print. A new track cannot restart an ID once any bytes went out. A silent attempt does not consume the key. The scope assumes labels are unique within a sequence. Distinct cartons with identical labels in that scope would be suppressed. Nothing persists across process restart.
* David at +6 now says “double zero” for 00. The decoder accepts recognized spelling words and a strict numeric suffix including “double zero” or “double 0”. Whisper Small receives trimmed audio without prompts or IDs. Both old and new files are evaluated by the same decoder. A file-only pass cannot count as live delivery.

Four new IDs are arranged in two pairs. Each pair crosses in both orders at −10° and +10°, and once facing the camera. The two angled conditions use different camera starting positions and lighting. These variables are not isolated. Scoring uses four unique prints, 16 angled encounters and four front encounters. The additional split control repeats the first front pair with tracker memory cleared at indices 7 and 24. It contributes no extra accuracy samples.

The camera moves at 0.32 m/s and cartons at 1 m/s. Source time checks cover 35 synchronized sets per run. Pose verification checks position, velocity and rotation against the scene. The fixed scoring zone uses carton centers within 1 m laterally. Windows monotonic heartbeat bounds measure freshness and serial output. WSL monotonic intervals measure processing separately. No clock offset is treated as a measured delivery duration.

The old tracker and panel code run against the same raw captures. The old and new readers share OCR weights and thresholds. Detection counts box crops. Read counts require the exact print on a pose-positive sample. A delivery requires a single start, a complete waveform, continuity of confident print, pose and track through the sample after serial completion, and an exact decoded transcript. A partial start is a failure even if its complete file would decode correctly.

## Repeat

Use a fresh writable copy of warehouse_online with the [prior bench setup](DIGITS.md). Prepare the shared sources, reserve the simulator and GPU, and use Windows PowerShell. The preparer validates the source hashes before capture. Never commit the raw captures, local model assets or audio.

```powershell
python -B prepare_angles.py
$cases = 'quadL104 quadL204 quadL004 quadL114 quadL214 quadL014 quadL124 quadL224 quadL134 quadL234 quadLsplit4'.Split(' ')
python -B angles/run.py @cases
python -B compare_recovery.py angles generate digits
python -B angles/listen.py $env:WHISPER_SMALL comparison @cases | Set-Content -Encoding ascii angles/final-decode.json
```

For existing private captures skip acquisition. Replay the new and previous trackers in separate Linux Python processes with NumPy and OpenCV under WSL.

```bash
python3 -B angle_review.py track angles > angle-track.json
python3 -B angle_review.py prior angles > angle-prior.json
```

In Windows, run the independent scoring and negative checks.

```powershell
python -B angle_review.py score angles angle-track.json angle-prior.json | Set-Content -Encoding ascii angle-local.json
python -B test_angles.py angles
```

The follow-up uses two additional double-zero IDs, swapped across two angled scenes. Both use David +4. Replay the comparison files against +6 using the same words. These two scenes combine angle, order, start distance and lighting. Compare voice settings only on the paired files.

```powershell
python -B zeros/run.py quadZ14 quadZ24
python -B compare_recovery.py zeros generate angles
python -B zeros/listen.py $env:WHISPER_SMALL comparison quadZ14 quadZ24 | Set-Content -Encoding ascii zeros/final-decode.json
```

```bash
python3 -B angle_review.py track zeros > zero-track.json
python3 -B angle_review.py prior zeros > zero-prior.json
```

```powershell
python -B angle_review.py score zeros zero-track.json zero-prior.json | Set-Content -Encoding ascii zero-local.json
```

Inspect the per-encounter results and first-write veto records, including interruptions. The audit verifies recorded Qwen input crops and responses without resampling. It uses paced null output and file transcription. Physical intelligibility, speaker cutoff, other label fonts and target-board timing remain open.
