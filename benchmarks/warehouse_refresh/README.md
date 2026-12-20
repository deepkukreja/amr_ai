# Revalidate a moving observation before speech

**Decision** — keep the faster class query and revalidation in simulation replay. The trial does not establish live safety, reliable carton naming, audible quality, Jetson performance or an end-to-end deadline.

## Matched results

We tested Qwen3.5 2B Q4_K_M on an RTX 4060 laptop. The new request sends a 224-pixel crop around projected returns, asks for one class and supplies the tracker's fallible class suggestion. The previous request included the full image and asked for class, color and an ID. Neither arm in the new comparison had OCR hints. Use this shortcut only for class-only lines. The two answers share evidence with the tracker, so agreement is not independent recognition.

| Same 20 occupied views, presented in both orders | Prior JSON | Short class query |
|---|---:|---:|
| Median uncached request | 685.4 ms | 259.2 ms |
| Uncached requests within 250 ms | 0/38 | 13/38 |
| Maximum uncached request | 726.5 ms | 338.0 ms |
| Correct class, unique views | 18/20 | 19/20 |

Median model-stage delay fell 62%. One unfamiliar object was incorrectly called a crate. The tracker disagreed, so the model could not independently authorize that line. On the prior ten development views a numeric crop-only query got 5/10 correct. Keeping the class hint recovered 10/10. These numbers apply to sampled occupied views, with no accuracy credit for repeated presentations.

The speech test compares process startup on every request with retaining a loaded Microsoft Zira synthesizer. It renders a new WAV for each accepted candidate. In four independent sessions on one fixed frame with no cached inference tokens, standard dispatch took 1079 and 1031 ms. Warm dispatch took 609 and 297 ms. All four produced identical 95,660-byte PCM payloads. These are individual trials from track delivery to null-sink submission, including model inference. They exclude startup of the resident service, sensor acquisition, tracking, device buffers and audible playback. Cached calls in other tests are marked separately.

## Source and identity

Slam recorded 155 synchronized RGB, depth and LiDAR triples across five simulated bays at 10 Hz. The rig moved 0.96 m per sequence past stacked clutter and aisle markings, with warmer light and lateral camera offsets. One irregular object crossed the corridor. A carton left at 2.4 s and a replacement crate entered at 2.7 s in another bay. The targets are scripted visual primitives. A cleared corridor can still have boxes outside it.

Model Training's geometry and appearance checks covered 107 occupied samples and rejected 48 without in-lane support. Nine track lifetimes covered five object identities. No lifetime spanned different truth identities, but fragmentation can cause missed responses or repeated descriptions across lifetimes. Correct specific labels covered only 2 of 45 carton and 42 of 45 crate views. Seventeen irregular views stayed unknown. The remaining 46 known-object views were also unknown. A class disagreement suppresses speech, even when the model guessed correctly.

Replay checks the source clock and receipt watchdog separately. Each independent scenario feeds precomputed track observations at recorded cadence while 2B runs. The voice worker checks session, sequence, track lifetime and label before synthesis, then requires newer evidence during synthesis and age at most 250 ms just before output. Replacements, missing observations, expiry, frozen input and duplicate submissions block output. Assertions apply at submission only, with no claim of interruption during playback. No speaker, microphone or motion API was used.

Integration ran two sets of 14 scenarios. In each, four independent positive sessions accepted a crate line, including the new crate after replacement. The other ten withheld output. Each accepted line was rejected on immediate duplicate dispatch. The late carton was withheld. Several other negatives ended on model disagreement before synthesis, so separate voice tests cover changes while rendering. The independent audit compared three track exports, ground-truth identities, input and audio hashes, all intermediate track updates and actual receipt age.

[Results](results.json) · [Prior prompt tests](profile.json) · [Repeat instructions](PROCEDURE.md)

Next validate new carton shapes and indistinguishable same-class replacements with live computation. Maintain the independent obstruction path even if no class is available.
