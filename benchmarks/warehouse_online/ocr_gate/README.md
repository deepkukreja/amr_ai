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

## Correction to completion scoring

Use [strict results](strict.json) for completion. The original finished status describes the waveform only. The per-block checks used the most recent processed observation and the original drain check covered simulated carton presence. Neither proved uninterrupted printed identity.

For each guarded reply, strict_completion requires a finished waveform and the same occupied track, session, sequence, class and printed ID with confidence at least 0.95 at every recorded observation from trigger through the first source bound at or after the later of serial drain and worker finish. False includes intentionally suppressed or interrupted attempts. Null identifies the class-only controls.

MX82 passed 6/6. HD47 passed 0/4 ordinary runs and both deliberate holds were suppressed. In quadshort24 the 33-block waveform finished with the correct physical carton present, but track changes with missing OCR occurred 44.79 ms before and 59.73 ms after the conservative drain boundary. Retain the 285 block observations and do not count this as continuous printed-ID completion.
