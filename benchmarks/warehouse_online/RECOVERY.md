# Carton ID recovery in a moving Gazebo warehouse

**Decision** Keep ID announcements experimental. The first blind test met the same-object timing criterion for all six targets. Four passed blind transcription. No microphone, physical speaker, Jetson, motion commands or remote operator were involved.

## First frozen test

Three moving pairs with varied lighting, lettering and offset were generated before the candidate was frozen. The two additional runs repeat the first pair for fault injection and do not increase the sample size. The prior [unseen set](UNSEEN_REVIEW.md) became development data. The simulator uses the label list to render the scene. The recognizer sees pixels and geometry only.

| ID | First write from successful trigger (ms) | Serial finish from first presence (ms) | Same print after finish (ms) | Whisper Small |
|---|---:|---:|---:|---|
| MD61 | 492 | 1153 | 58 | MD61 |
| YQ23 | 402 | 1571 | 33 | YQ23 |
| IA21 | 602 | 1150 | 37 | 821 |
| FA01 | 322 | 1057 | 22 | F01 |
| QT75 | 669 | 1454 | 1.29 | QT-75. |
| WM69 | 375 | 1316 | 12 | WM69 |

[Full results](recovery-results.json) and [paired comparison](recovery-pairs.json). Of 102 pose-positive frames, 96 had a box crop. On identical crops the prior reader accepted 94 correct and the new reader 96 correct, with no wrong accepts. Six frames lacked a crop. Space removal and one wider same-frame retry preserve a 0.95 minimum character confidence. The matched audio comparison scored 4/6 with either wording. It includes one leading zero and no Z. Diction development scores do not generalize to this sample.

YQ23 lost continuity on its first ordinary attempt. One inter-frame freshness gap exceeded 250 ms in this run. The silent attempt was discarded. A new observation triggered new inference, followed by confirmation before output. In the deliberate loss case, row 18 hid a valid YQ23 read, row 19 retriggered, and one exact announcement finished with 65 ms to the confirming sample. In the delay case no MD61 bytes escaped after replacement by YQ23. Once any PCM is sent the retry budget for that track is exhausted.

## Measurement

Each live run uses 35 sets at 10 Hz simulation time, front 480 × 270 RGB-D and LiDAR for geometry, three additional 320 × 192 RGB views for load. Qwen 3.5 2B Q4_K_M checks class. CPU English PaddleOCR reads the panel. Zira +6 renders to file. Windows monotonic time from the first stream bound drives expiry and paced 20 ms null writes. The audit reconstructs serial finish including scheduling slips and takes the later of that and the recorded end. This estimates software completion only.

The independent replay checks all six raw files per set, reruns geometry, tracks and OCR, reconstructs the Qwen crop and Zira WAV, and compares pose identity with every confirmed ID through the first observation at or after finish. Missing, changed, low-confidence and expired confirmations must fail. The verifier checks the recorded Qwen response and crop without resampling the model. Blind Small consumes trimmed finished audio without ID prompts. Only case, spacing and punctuation are ignored. A transcription miss alone cannot distinguish poor diction from decoder error.

## Separate second-letter A challenge

After IA21 and FA01 became development examples, reducing Zira to +3 for second-letter A recovered both in a file test. The challenge used four additional unseen IDs frozen before the slower worker ran. Each pair uses the first or second scene recipe. The change remains experimental.

[Live audit](challenge-results.json) and [paired comparison](challenge-pairs.json). OCR recovered one extra correct read, from 62 to 63 of 68 visible frames. Four frames lacked box crops and one read abstained. Zero incorrect accepts. Both old and new file variants decoded 3/4. KA85 was heard as K85 in both. There is no demonstrated overall pronunciation gain.

HA94 and SA09 remained silent after two failed attempts each. The runs had nine and seven intervals respectively where previous evidence exceeded 250 ms before the next observation became available. SA09 also lost a read at frame 5. These losses preceded output. The results cannot attribute them to speech duration. DA07 finished after 1454 ms from first presence with confirmation 78 ms later and exact decode. KA85 finished after 1325 ms with confirmation 24 ms later and failed transcription. The live combined score is 1/4. Do not infer correct spoken delivery from the higher file score.

Retain the freshness guard and the silent retry. Keep the slower voice in challenge only. Next measure acquisition and processing delays separately, then compare phonetic spelling with literal spelling on a new blind set and verify it with a listener.

## Repeat

Use a disposable copy of this directory and the [carton bench dependencies](CARTON_REVIEW.md), including sibling warehouse_refresh and vision-ab/ocr. Reserve the single simulator and GPU slot. Run Windows PowerShell from warehouse_online with the local Whisper Small path configured. Shared sources come from recovery. Published hashes normalize LF and restore the original final empty line of the speech worker. The simulation generates private files in fresh subdirectories. These cases are now regression fixtures.

```powershell
python -B -m unittest discover -s recovery -p test_retry.py
foreach ($file in 'run.py','producer.py','read_id.py','listen.py','retry.py') {
  Copy-Item "recovery/$file" challenge/
}
python -B recovery/run.py quadF14 quadF24 quadF34 quadFhold4 quadFdrop4
python -B recovery/listen.py $env:WHISPER_SMALL quadF14 quadF24 quadF34 quadFhold4 quadFdrop4 | Set-Content -Encoding ascii recovery/final-decode.json
python -B challenge/run.py quadA14 quadA24
python -B challenge/listen.py $env:WHISPER_SMALL quadA14 quadA24 | Set-Content -Encoding ascii challenge/final-decode.json
```

For retained local captures skip acquisition. First run under WSL with Python, NumPy and OpenCV, then use Windows for file synthesis and the paired comparisons. Both comparisons replay the original id_verify baseline. Inspect the result fields even when the audit exits successfully.

```bash
for r in recovery challenge; do
  python3 -B recovery_review.py track "$r" > "$r-tracks.json"
done
```

```powershell
foreach ($r in 'recovery','challenge') {
  python -B recovery_review.py score $r "$r-tracks.json" | Set-Content -Encoding ascii "$r-local.json"
  python -B compare_recovery.py $r generate id_verify
  python -B "$r/listen.py" $env:WHISPER_SMALL comparison | Set-Content -Encoding ascii "$r/comparison-transcript.json"
  python -B compare_recovery.py $r score | Set-Content -Encoding ascii "$r-pairs-local.json"
}
```
