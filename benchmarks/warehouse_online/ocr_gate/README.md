# Carton ID recheck in moving Gazebo

Ten isolated live runs used the four-camera fixture, Qwen3.5 2B Q4_K_M for class agreement, and a CPU PaddleOCR recognition model on the front panel crop. The detector supplies the ROI. A box read must have two uppercase letters and two digits with minimum CTC character score 0.95. The initial ID is rendered in parallel with Qwen. Before the first silent write and every 20 ms block, the latest processed observation must still carry the same ID, track and class, have advanced and meet the existing 250 ms age bound. A failed check interrupts the line. Printed text is never taken from the pose answer key.

[Run statistics](verified.json) include all attempts. Of six guarded runs, two forced the first reply to wait through replacement. Both recorded MX82 at the check and sent zero HD47 blocks. In four ordinary runs HD47 completed once, stopped early twice and never started once. MX82 finished six times. All 285 submitted blocks matched the current printed ID. The independent pose window extended through modeled serial drain and the next sampled observation. No physical speaker, microphone, motion commands or acoustic verification. Silence and interrupted IDs remain usability failures.

Median added per-box image validation, decode, crop and OCR time was 13.48 ms across 174 frames, p95 16.24 ms. Compare class-only runs 14 and 24 with check14 and check24 at Zira rate 3, then 34 and 44 with short14 and short24 at rate 7. Exclude holds and missing starts. Trigger-to-first-write changes by matched position and rate ranged from -33 to +239 ms. Small samples, changing model times and different utterances preclude attributing these shifts solely to OCR. Rate 7 is the checked-in setting. Numbers are simulation observations and do not certify other fonts, lighting, orientations or real-time hardware.

## Repeat on the benchmark host

Follow the parent live setup. Supply the pinned en_PP-OCRv5_rec_mobile_infer.onnx under benchmarks/warehouse_vision/ocr with CPU onnxruntime available on Windows. The local workspace also accepts the vision-ab/ocr layout. Use a free GPU and isolated Gazebo partition rbw_ocr_guard_7318. From warehouse_online run the following with unused output names. Names beginning quadbase are explicitly class-only controls. Use only bay 4. The hold marker delays the first answer. Run with assertions enabled.

~~~powershell
python -B ocr_gate/run.py quadbase54 quadtest54 quadtesthold54
python -B ocr_gate/verify.py quadbase54 quadtest54 quadtesthold54
~~~

Inspect the status and block counts as well as the verifier exit code. The verifier checks submitted blocks against withheld identity and permits safely interrupted speech. Raw recordings, images, model weights and WAVs remain local.

## Warm-start serial completion follow-up

From warehouse_online with the same dependencies use new names in a disposable copy. For the retained Windows workspace replace ocr_gate below with id_drain.

```powershell
python -B ocr_gate/run.py quadWarm14 quadWarm24 quadWarmhold4
python -B ocr_gate/drain.py quadWarm14 quadWarm24 quadWarmhold4
python -B ocr_gate/listen.py ../offline-speech-replay/small.pt quadWarm14 quadWarm24 quadWarmhold4
```

Use the local multilingual Whisper Small file for offline transcription. No physical output. The fixture remains 1.0 through 4.4 s, 35 sets per pass, four cameras, front depth and LiDAR. The simulator signals at 0.5 s for an unrelated random image to warm Qwen. The first observed printed candidate starts classification and synthesis. Silent writes require an advancing confirmed track with a matching ID. Unreadable or changed IDs invalidate the origin. No corridor or 250 ms gate change. The original column in verified.json belongs to the previous implementation.

Two early attempts without the extra warm query completed HD47 at the sink but failed confirmation at the next sample (2.3 s). In the warmed trials five started IDs passed through the first sample after serial completion with unchanged track and printed code, including two ordinary HD47 to MX82 swaps. The third trial delayed HD47 until MX82 and emitted no obsolete blocks. From first observed presence, starts took 405?591 ms and serial completion 979?1156 ms. The next sample confirmed the same track 17?112 ms later. See drained.json. Serial drain is a conservative calculation from actual paced null writes, not a measured physical speaker.

Zira rate +7 received H D 4 7. and M X 8 2. The two distinct trimmed PCM inputs yielded HD 47. and MxA2. with Whisper Small (see transcript.json). MX82 intelligibility remains unverified. Slower rates +4 to +6 and digit words also produced the A-for-eight substitution in development. This proves timing for synthesized ID strings only. No robot motion or hardware claim.
