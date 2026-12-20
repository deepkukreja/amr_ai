# Qwen3.5 with YOLOE-26s and PP-OCRv5 on Gazebo warehouse images

**Decision** — retain 2B for further offline experiments. Neither configuration is ready to announce object identity or clearance. The only additional success with 4B was the red crate. Both invented a brown box in an empty aisle, labeled the unfamiliar orange obstruction as a brown box, and called the yellow crate a box. Use independent geometry for presence, allow unknowns and retest with a warehouse-specific detector on new scenes. Never use these predictions to authorize motion.

| Measured on RTX 4060 Laptop, Windows and WSL CPU workers | Qwen3.5 2B Q4_K_M | Qwen3.5 4B Q4_K_M |
|---|---:|---:|
| Exact foreground class, color and ID together | 4/8 | 5/8 |
| Color including empty | 6/8 | 6/8 |
| ID selection, printed / absent | 4/4 and 4/4 | 4/4 and 4/4 |
| Warm serial pipeline median, seven uncached requests | 1382 ms | 2198 ms |
| Warm serial median, all eight including one cache hit | 1311 ms | 2179 ms |
| Warm Qwen stage median in that eight-image run | 645 ms | 1270 ms |
| First Qwen call in pipeline after unloading, workers warm | 8204 ms | 11278 ms |
| Ollama reported loaded GPU allocation | 1552 MiB | 2995 MiB |
| Detector / OCR maximum sampled worker RSS in pipeline | 965 / 118 MiB | 965 / 116 MiB |

The serial clock runs from dispatch of a saved image to YOLOE through OCR and parsed JSON. Includes interprocess transport and equality checks against prior results. It excludes speech, camera capture and GPU allocation queries. One 743-token cache hit per model reused the initial warm-up image. Use the seven zero-cache observations for latency. This is a small developer experiment with variable host load, no concurrent navigation, no Jetson measurement and no moving trial. Timing order in the serial run was 2B then 4B. Separate CPU invocations peaked at 1183 MiB detector RSS and 281 MiB OCR working set on independent repeat. These are separate measures, not a combined memory peak.

## Verification and negative evidence

* Eight distinct 960 by 540 static Gazebo images. Independent SHA-256 matching and CPU reruns reproduced identical joined observations. Model Training supplied the detector, Replay the OCR path and Slam the simulator. Integration ran both models, repeated with reversed order and fresh component outputs, then ran a third comparison with resident workers. Predictions matched on all three structured passes. Repeated views do not increase sample size.
* YOLOE-26s produced **zero** boxes at confidence 0.25 across seven occupied and one empty view. A separate exploratory 0.01 threshold produced boxes on only three views with a highest score near 0.026. Never used those for scoring. All measured decisions therefore depended on full images and OCR, with no positive detector support. This test cannot show that adding YOLOE helped.
* PP-OCRv5 recognized six of six English IDs inside their respective image regions, with no false text. Both models selected the left ID on both paired scenes. Constrained decoding restricts ID to recognized strings or null. This is association accuracy, not standalone generative OCR. With no recognized text only null is admissible.
* Unrestricted JSON pilot with a 96-token limit scored 0/8 and 2/8 strict joint matches. The small model copied observations and truncated four warm responses. The larger model used noncanonical class strings. We then changed both prompt order and schema for both sizes, without adding ground-truth IDs. This makes the eight images development data. An earlier exploratory default 2B Q8 run timed out and is excluded. Initial model startup was highly variable.
* The static visual test cannot demonstrate depth registration, safe stopping, or real-world warehouse accuracy. No motion interface was exercised.

See [the repeat procedure](PROCEDURE.md) and [aggregate receipt](summary.json) for versions, pinned model digests, per-image elapsed times, cached tokens and failures.
