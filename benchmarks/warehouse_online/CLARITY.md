# Processing delay and phonetic carton IDs

**Decision** Retain early image encoding as a simulation optimization candidate. Do not enable automatic phonetic announcements. The original confidence, object continuity and 250 ms expiry checks remain in force. This test used file synthesis, paced null writes and machine transcription. It does not establish human intelligibility, audible interruption, robot performance or Jetson timing.

## Fresh blind results

The primary runs and reverse-order repeats each saw 105 matching front PNG hashes. In each series, 78/102 pose-positive frames were read correctly with zero wrong accepts. Six had no box crop. All 18 eligible AA00 crops were rejected. Its file-only transcription cannot count toward live delivery.

| Series | Median age at decision (ms) | Acquisition to observation (ms) | Gaps over limit / 102 | Started | Strict finish | Correct and on time |
|---|---:|---:|---:|---:|---:|---:|
| [Literal, shared](literal-results.json) |119.63|25.75|56|2|2|0/6|
| [Phonetic, shared](clarity-results.json) |103.46|21.05|24|2|1|0/6|
| [Phonetic, quiet](quiet_clarity-results.json) |88.30|17.06|5|5|5|2/6|
| [Literal, quiet](quiet_literal-results.json) |83.50|16.39|0|5|5|2/6|

The age metric ends after observation and any OCR, before the asynchronous model decision. The first change alone showed no consistent reduction. In the shared phonetic run, WA76 stopped after 860 ms when identity evidence failed. Count this as partial delivery. In separate controls the delayed WA76 sent zero bytes after replacement and IQ89 recovered once after a forced unreadable frame. That retry passed timing but missed transcription.

The [matched audio test](clarity-pairs.json) yielded 2/6 literal and 3/6 phonetic exact ID decodes after normalization. Median clip length rose from 692 to 869 ms. Both recovered BA67. Phonetics recovered AT99 and AA00 but lost SM76. Neither recovered WA76 or IQ89. Phonetic scoring maps recognized spelling words and numbers back to an ID without a list of permitted targets. Literal scoring strips punctuation and spaces and folds case.

## Follow-up on the same fixtures

After the initial tests, the overlap worker began lossless encoding at the front RGB callback. The tracker still waits for all six channels, verifies stamps and hashes, and uses the earliest heartbeat bound. Only the encoding work overlaps sensor arrival. A separate speech setting in the same run reduced Zira from +6 to +4 to explore the time cost of slower pronunciation. These IDs were already known at this stage.

In the [+4 experiment](overlap-results.json), 104/105 PNGs were ready by complete sensor acquisition. Acquisition to observation fell to 10.28 ms and median age to 73.96 ms. One interval exceeded the deadline. Two of five starts finished and only AT99 decoded exactly. WA76, BA67 and SM76 were cut off. The IQ89 transcript included “quiback” and was rejected without a special exception.

With [early encoding and the original +6 phonetics](fast_clarity-results.json), 104/105 PNGs were ready by acquisition. Median age was 71.69 ms and acquisition to observation was 10.37 ms, compared with 88.30 and 17.06 ms in the quiet phonetic control. Zero intervals exceeded the deadline. All five starts finished on the same carton, confirmed 11–95 ms later. First write from trigger took a median 345 ms. Serial finish from first presence took a median 1245 ms. Only BA67 and AT99 met both transcription and timing. AA00 remained silent. The sample is small, the run order was fixed and this is a repeat on known images. Preserve the faster pipeline for further testing and investigate repeated glyphs and speech clarity independently.

## Protocol

The independent test uses three fresh pairs in moving Gazebo warehouse scenes with light, font and offset variation. One ID ends in 00 and three have A as the second letter. IDs were frozen in variants.json before acquisition and kept out of the model prompt and transcription. These are now regression fixtures. Each run contains 35 synchronized 10 Hz simulation samples from four cameras, front depth and LiDAR. Only the front sensor set supplies recognition. The Qwen 3.5 2B model checks the class and English PaddleOCR reads IDs. The read-only consumer cannot drive the robot.

The baseline uses the published recovery runner and literal letters at Zira +6. The candidate builds the exact PNG, NPY and NPZ bytes in memory and feeds them to the same tracker before persisting the assets. It initializes OCR before capture, reuses verified PNG bytes for the model and speaks two phonetic words at +6. These changes are bundled. The paired WAV comparison isolates wording. Each clip is freshly synthesized from its ID. Unprompted Whisper Small runs after acquisition and receives only the trimmed waveform. A completed live clip inherits that transcript only after matching full WAV SHA-256, text, mode and trim bounds. Reported file accuracy includes targets for which the live system stayed silent.

The initial series shared CPU time with speech development. The repeat ran in reverse order after that work stopped. No claim of identical external load or statistically significant speedup. Repetitions count as six unique IDs. The first pair also tests delayed replacement and a forced unreadable observation. All raw images, audio, poses and model weights remain local.

The audit replays raw tracking, reconstructs the Qwen crop, reruns OCR, verifies PCM and track continuity through the next bound after serial finish and injects invalid confirmations. Sensor time is simulation time. Windows monotonic heartbeat bounds measure conservative age and audio scheduling. WSL monotonic intervals measure callback spread and processing. No cross-clock subtraction. A deadline gap means the next result became available more than 250 ms after the previous bound. That can happen even if both individual frames appear fresh.

## Repeat procedure

Start in a fresh writable copy of warehouse_online with the [local dependencies](CARTON_REVIEW.md) and exclusive Gazebo and GPU access. Commands use Windows PowerShell except the track replay. Keep the resulting large run folders local. Run the following to prepare the baseline and shared modules.

```powershell
foreach ($f in 'run.py','producer.py','read_id.py','retry.py','speech.py','quad_voice.ps1','listen.py') {
  Copy-Item "recovery/$f" literal/
}
foreach ($f in 'read_id.py','retry.py','listen.py') { Copy-Item "recovery/$f" clarity/ }
Copy-Item clarity/variants.json literal/
Copy-Item -Recurse clarity quiet_clarity
Copy-Item -Recurse literal quiet_literal
foreach ($f in 'run.py','read_id.py','retry.py','speech.py','listen.py','phonetic_score.py','variants.json') {
  Copy-Item "clarity/$f" overlap/
  Copy-Item "clarity/$f" fast_clarity/
}
Copy-Item overlap/producer.py fast_clarity/
Copy-Item clarity/quad_voice.ps1 fast_clarity/
python -B literal/run.py quadP14 quadP24 quadP34
python -B clarity/run.py quadP14 quadP24 quadP34 quadPhold4 quadPdrop4
python -B quiet_clarity/run.py quadP14 quadP24 quadP34
python -B quiet_literal/run.py quadP14 quadP24 quadP34
python -B overlap/run.py quadP14 quadP24 quadP34
python -B fast_clarity/run.py quadP14 quadP24 quadP34
```

With retained captures, skip acquisition. From WSL with OpenCV and NumPy run

```bash
for n in clarity literal quiet_clarity quiet_literal overlap fast_clarity; do
  python3 -B clarity_review.py track "$n" > "$n-tracks.json"
done
```

Return to Windows. Generate comparison clips once in a new comparison directory. Inspect summaries, individual replies and failures even if the scripts exit successfully.

```powershell
python -B compare_recovery.py clarity generate recovery
python -B clarity/listen.py $env:WHISPER_SMALL comparison | Set-Content -Encoding ascii clarity/comparison-transcript.json
python -B compare_recovery.py clarity score | Set-Content -Encoding ascii clarity-pairs-local.json
python -B clarity_join.py .
python -B overlap/listen.py $env:WHISPER_SMALL quadP14 quadP24 quadP34 | Set-Content -Encoding ascii overlap/final-decode.json
foreach ($n in 'clarity','literal','quiet_clarity','quiet_literal','overlap','fast_clarity') {
  python -B clarity_review.py score $n "$n-tracks.json" | Set-Content -Encoding ascii "$n-local.json"
}
```
