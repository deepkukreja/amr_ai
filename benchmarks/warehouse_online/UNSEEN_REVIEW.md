# Moving carton transfer to unseen IDs

**Hold unseen-ID speech release.** In three ordinary runs, two of six cartons produced complete ID audio with uninterrupted printed identity. One of those two also passed exact offline transcription. The fourth run deliberately repeated a pair to test replacement and is excluded from these denominators. [Audited results](unseen-results.json) include rejected readings, timings, control outcomes and hashes.

| Fixture ID | Correct accepted reads / corridor frames | Trigger to start / finish | Result |
|---|---:|---|---|
| VV52 | 1/15 | Silent | Only the last eligible crop qualified. The ID was unreadable when the reply was ready. |
| HZ80 | 18/19 | 376 / 881 ms | Confirmed 46 ms later. Whisper Small returned H-C-E. |
| IV29 | 13/15 | Silent | A 0.615 reading interrupted confirmation. |
| AP04 | 17/19 | Silent | A 0.94 reading broke continuity. The first attempt remained invalid after recovery. |
| IY47 | 0/15 | Silent | Often decoded as Y47, rejected by format. |
| YZ73 | 18/19 | 556 / 1332 ms | Confirmed 27 ms later. Exact transcript. |

Across 102 ordinary corridor frames 67 accepted readings were correct and zero incorrect readings were accepted. These are repeated views of six objects. VV52 often decoded as VV5 2 below the 0.95 threshold. For IV29 and AP04 later readings recovered, but the runner allows one attempt per track. A future recovery strategy needs new evidence and separate duplicate controls. Do not reuse stale IDs or treat these six now-known codes as a fresh holdout.

In the replacement control VV52 sent zero blocks after HZ80 appeared. HZ80 completed once in 790 ms and was confirmed again 91 ms later. Its WAV matched the ordinary run, so this is one distinct transcription failure. All 91 submitted blocks used the correct current identity. No consumer motion requests were recorded.

## Scope and method

The [fixture](unseen_fixture/producer.py) varies light, carton colour, print size and displacement and adds straps, pallet loads, an additional label-like surface, benches and bollards. Two cartons cross the moving rig's view. The three pairs were freshly generated within the supported two-letter, two-digit format, including a leading zero. [Variant definitions](unseen_fixture/variants.json) were frozen before launch, with Windows-byte digest d077e7ff80cd24eef2e20ec031ad724890216cd6bb68e7f14863ceb97b99f927. Unseen refers to the previous project fixture, with no assertion about training data. The producer alone reads those definitions until scoring. The [5d8a3a9 runner](https://github.com/deepkukreja/amr_ai/tree/5d8a3a9bcfebbf5b68694cc1224ba4bcb58410f4/benchmarks/warehouse_online/id_verify) was unchanged.

Four-camera load here means front 480 × 270 RGB-D, three 320 × 192 RGB views and LiDAR. Only the front view supplies recognition crops. English PaddleOCR reads IDs. Qwen 3.5 2B checks the box class. Each run recorded 35 synchronized sets. The verifier independently replayed tracking on 140 sets, checked 840 raw asset hashes, reconstructed model crops and reran OCR. Post-run scoring used poses withheld from inference and checked the correct printed ID, confidence, source freshness, session and track through the next sample after serial audio completion. Negative tests removed the confirmation or changed its label, track, score or age.

Times begin at the earliest Windows callback heartbeat bound for the triggering sample. Completion includes the final PCM block duration. From first sampled presence, ordinary HZ80 and YZ73 finished at 995 and 1440 ms. No physical sound was emitted. Blind local Whisper Small decoding on the two distinct submitted waveforms reproduced the same mapping in reverse order. This is an intelligibility proxy, not a human listening test. Results do not qualify a physical speaker, Jetson or other warehouse.

## Repeat

Use the [carton bench environment](CARTON_REVIEW.md), including local models. Start from a fresh writable copy of warehouse_online. Keep capture folders private. The preparation step copies the pinned files and restores the original Windows byte formats. The script refuses mismatched frozen hashes. Use the following Windows PowerShell commands in a reserved simulation slot.

```powershell
python -B unseen_review.py prepare unseen
python -B unseen/run.py quadU14 quadU24 quadU34 quadUhold4
python -B unseen/listen.py $env:WHISPER_SMALL quadU14 quadU24 quadU34 quadUhold4 | Set-Content -Encoding ascii unseen/final-decode.json
```

For retained observations skip those commands. Recompute the detector and tracker from the local raw captures with Linux Python in WSL.

```bash
python3 -B unseen_review.py track unseen > unseen-tracks.json
```

Then score in Windows with Zira, OpenCV and ONNX Runtime. No new model requests or simulator are needed for this audit.

```powershell
python -B unseen_review.py score unseen unseen-tracks.json | Set-Content -Encoding ascii review-local.json
```

Successful script execution means evidence integrity checks completed. Inspect targets and replies for product failures. Timing and model results may vary on a fresh run.
