# Printed carton ID completion

**Pass for the three combined four-camera Gazebo trials with paced silent playback.** Two ordinary HD47 to MX82 transitions completed both announcements. A held HD47 response sent no PCM after replacement. MX82 finished once in that trial. These are repeat passes of one fixture. They do not measure intelligibility for a person or a physical speaker.

| Run | ID | First block ms | Serial finish ms | Confirmed again ms after finish |
|---|---|---:|---:|---:|
| quadFace14 | HD47 | 334 | 1086 | 29 |
| quadFace14 | MX82 | 353 | 914 | 103 |
| quadFace24 | HD47 | 305 | 1056 | 63 |
| quadFace24 | MX82 | 280 | 840 | 5 |
| quadFacehold4 | MX82 | 264 | 825 | 75 |

Times use the earliest Windows heartbeat bound for the origin set, before OCR. The end is the later of the runner's end and the serialized completion of all submitted bytes. A confirmation is the first set with a bound at or after that end. The 5 ms interval is a sample offset, not the time remaining until disappearance. Continuity between samples is unobserved.

## What changed

* [Engineering's strict audit](https://github.com/deepkukreja/amr_ai/commit/d85c46e00a2dba8b5f506351453f50ce29e76608) found the earlier completed HD47 waveform lost its printed track. At 2.3 s the label overlapped only five pixels of the clipped hit. Both carton labels were visible. Searching the whole image would mix candidates.
* The opt-in connected_panel path extends visual association only along a single current depth surface. At least four of five depth rows must agree within 9 cm of the supported range. A disconnected surface, insufficient overlap or multiple candidates prevents unique panel association. No change to the motion corridor or 250 ms age limit. [Paired replay](panel-results.json) preserved occupancy and support, recovered HD47 on 4baa18f224ae and increased correct reads from 29 to 32 per 35 frames across six saved sequences. The two ambiguous boundary frames remain unlabelled. The centre clearance frame has no track.
* [Intelligence's warmed runner](https://github.com/deepkukreja/amr_ai/commit/5463b33e1f4f0bb9b079ffb55cd623583723c861) uses unrelated noise to warm Qwen 3.5 2B and starts inference at the first observation. Writes still require continued observations. [Original replay](cartons.json) independently reproduced both early HD47 failures and five warm timing passes. Whisper Small decoded the old MX82 as MxA2.
* The combined runner uses Zira rate +6 and groups the numeric pair. The ID comes from fresh English PP-OCRv5 reads with minimum character score 0.95, while Qwen checks the class. [Combined results](confirmed.json) bind the exact two regenerated WAV hashes to blind offline transcriptions of the submitted audio spans. Whisper Small returned “HD 47.” and “MX82”. Phrasing was selected on these IDs, so this is an in-fixture regression. It is not evidence of general ID accuracy.

## Reproduce

Use the parent warehouse benchmark setup and the Windows/WSL environment from the linked runner. Use a disposable copy of the benchmark tree. Put en_PP-OCRv5_rec_mobile_infer.onnx in the sibling vision-ab/ocr directory alongside warehouse_online, with onnxruntime installed or available in its deps directory. Model digest is in confirmed.json. Use local Whisper Small weights with SHA256 9ecf779972d90ba49c06d968637d720dd632c55bbf19d441fb42bf17a411e794. Keep models, raw captures and WAVs private. The simulator requires a free slot, Jazzy, Harmonic, the guarded small_warehouse.sdf, Python OpenCV, NumPy, PIL and psutil. The Windows runner uses Ollama and unloads its model on exit.

From warehouse_online in PowerShell with fresh output names and a local checkpoint path in WHISPER_SMALL, run

```powershell
python -B id_verify/run.py quadFace14 quadFace24 quadFacehold4
python -B id_verify/listen.py $env:WHISPER_SMALL quadFace14 quadFace24 quadFacehold4 | Set-Content -Encoding ascii id_verify/final-decode.json
python -B verify_cartons.py id_verify quadFace14 quadFace24 quadFacehold4
```

For an independent check of retained files, skip the first two commands. Use the retained id_verify folder as the first argument. The verifier regenerates both expected files without audio devices, rechecks raw hashes, OCR crops, panel position against withheld poses, model input hashes, timestamps, track lifetime, PCM bytes and post-drain prints. Negative controls substitute a missing label, changed track, low score, expired sample and missing confirmation. Recheck all three recorded tracks under Linux with the following commands.

```bash
(cd det/fast && python3 -B -m unittest test_track test_contact)
python3 -B panel_replay.py replay id_verify quadFace14 quadFace24 quadFacehold4 > /tmp/face-rows.json
```

For the earlier six sequences, replace id_verify with the retained id_drain directory and use quadEarly14 quadEarly24 quadEarlyhold4 quadWarm14 quadWarm24 quadWarmhold4 in order. Run panel_replay.py score id_drain with the resulting JSON path on Windows. Use verify_cartons.py id_drain with those six names for the previous timing receipts.

Tests used 480 by 270 front RGB-D, three 320 by 192 RGB views and a single scan. Only the front view supplied IDs. No navigation, physical audio, Jetson or real-time hardware claim. No consumer commands.
