# Moving warehouse detection in Gazebo

**Decision** — use geometry for read-only replay presence. Keep generated descriptions out of current-state reporting. None of the 32 Qwen answers met the experimental 250 ms age limit.

Slam captured four sequences of four frames with stocked racks and packages beside the aisle. Integration independently repeated the capture with the start shifted 15 cm, crossing reversed, different colors and new codes. Each co-located RGB-D and LiDAR rig advanced 0.96 m. The crossing moved 3 m. Frames were sampled at 1, 2, 2.5 and 4 simulation seconds. These are correlated synthetic views. Models ran on saved data from moving sensors, without navigation, speech or physical hardware.

| Result | First capture | Variant |
|---|---:|---:|
| Occupied views detected | 10/10 | 10/10 |
| False in-lane reports from unfiltered 2B with contour hints | 6/6 | 6/6 |
| False in-lane reports after geometry | 0/6 | 0/6 |
| Carton and crate classes corroborated at source time | 8/8 | 8/8 |
| Irregular object retained as unknown | 2/2 | 2/2 |
| Valid IDs retained, wrong IDs | 7/8, 0 | 7/8, 0 |
| Median check with arrays resident | 0.548 ms | 0.510 ms |
| Median CPU contour pass with image read | 23.54 ms | 22.58 ms |
| Median CPU PP-OCRv5 | 483.7 ms | 468.4 ms |
| Median uncached 2B response with contour hints | 1092 ms | 1097 ms |

The detector uses an optical slice at 0.70 m height, 0.35–3.5 m forward and ±0.5 m laterally. Three contiguous LiDAR returns must agree with the five-row median depth within 10 cm. No support is never clearance. Low or overhanging obstacles may be missed. Both sensors share simulation rendering assumptions.

Both YOLOE-26s prompt sets at confidence 0.25 produced zero boxes on the first 16 frames. Changing the previous left-item question to an aisle question still produced six false in-lane guesses. Packages were visible outside the corridor. Model Training provided two static-scene contour heuristics. The 7-pixel opening preserved color and panel cues. The 35-pixel alternative missed the named targets. Solidity measures shape, not probability. The first capture informed selection. The second reused the fixture geometry. No generalization to real warehouses is established.

Names require a unique aligned proposal and Qwen agreement. Color is withheld. IDs require OCR agreement at 0.90 or higher inside the support. Independent checks also test depth at label center and code format. One KD63 was below threshold and one VF26 missing. Reverse-order replay reproduced the answers. Qwen3.5 2B Q4_K_M used 1551.5 MiB reported GPU allocation on an RTX 4060 laptop. Timing excludes transport and the stage medians are separate. The quick path was tested with 288 missing, skewed, frozen or expired cases. Suppression uses measured model wall durations in replay, without comparing wall and simulation clocks. A future live consumer must recheck track identity and freshness at delivery.

[Verification](verified.json) · [Controls](receipt.json) · [Fault tests](timing.json) · [Repeat procedure](PROCEDURE.md)
