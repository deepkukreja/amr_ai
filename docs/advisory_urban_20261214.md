# Night acquisition and exact target recovery, 14 December 2026

**Retain COCO YOLO26s.** Across 46 consumed development clips, the agreement rule improved both total matches and false alarms over [da2e326](advisory_natural_20261213.md). It recovered the exact December 6 daytime label lost between 5dfca79 and da2e326, lost a different daytime target, and gained a night target. Night false alarms rose by one. The stricter single head is preferable for studying false alarms. Neither qualifies for promotion.

| Method | Day TP / misses / FP | Night TP / misses / FP | TP / 30 | FP | Precision |
|---|---:|---:|---:|---:|---:|
| Prior advisory | 9 / 6 / 9 | 9 / 6 / 8 | 18 | 17 | 51.4% |
| Urban strict | 7 / 8 / 1 | 10 / 5 / 3 | 17 | 4 | 81.0% |
| Urban midpoint | 11 / 4 / 16 | 10 / 5 / 15 | 21 | 31 | 40.4% |
| Agreement | 9 / 6 / 4 | 10 / 5 / 9 | 19 | 13 | 59.4% |

Day covers 25 clips and night 21. All three options recovered the previously lost target using the same frame and reviewed truth index after one-to-one IoU 0.50 matching. The agreement rule accepts strict suggestions and lower-scoring midpoint suggestions supported by the prior advisory on the same proposal, before deduplication at IoU 0.85. The midpoint and agreement experiments were proposed after viewing development results. These are exploratory comparisons. The frozen 13 tuning crops alone supplied the numerical thresholds. There was no new holdout scoring.

## Training evidence

[ThirdEye Labs Indian Road Driving Dataset](https://huggingface.co/datasets/thirdeyelabs/indian-road-dataset), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), revision f9e0a43dcb47c92afd1209de5a35cd5af19438f4. Reviewed 23 candidate crops from four additional archives. Confirmed nighttime three-wheelers in two clips and excluded one with a 57-second interval overlap against training. Added one front-angle three-wheeler and two cars from three separate night clips. The additions passed exact content, clip, sampled GPS and sequence checks against the current fit, tuning, controls and development splits. Historical GPS remains partial. The 47 training crops comprise 15 three-wheelers, 21 cars and 11 trucks. One repeat training view is inherited.

The frozen [DINOv2 Small encoder](https://huggingface.co/facebook/dinov2-small) uses Apache 2.0 weights at ed25f3a31f01632728cabb09d1542f84ab7b0056. A linear head consumes normalized 384-dimensional CLS vectors. Tuning selected 0.95. The exploratory midpoint between the highest negative and lowest positive target probability was 0.51657. Both rejected all three separate car controls. The sample is too small to estimate field reliability. Changes in data and encoder cannot be attributed separately.

All 298 scored COCO proposals (208 car, 56 truck, 34 bus) remained identical in geometry, order, scores and labels. Advisory scores stay separate from class-free obstacle geometry. No other classes were scored. CUDA fit and saved proposal replay only. CPU, export parity and live two-head latency remain untested. Require the [fresh promotion gate](three_wheeler_advisory_development_20261212.md#evidence-for-a-promotion-decision) including zero counted target false positives before reconsidering deployment.

## Reproduction

Use the private WSL inputs, cached encoder and predictions. The first two commands rescore saved outputs. The third reconstructs agreement from saved proposals and verifies existing output if present. The last three print paired summaries. Use the pinned commits for earlier run writers. All published [receipts](../results/research/20261214) are aggregate only.

```bash
.venv/bin/python -m scripts.evaluation.evaluate_three_wheeler_advisories datasets/indian_three_wheeler_promotion_v1/freeze.json datasets/indian_three_wheeler_followup_freeze_v1/freeze.json results/local/three_wheeler_promotion_v1_reference/predictions.local.json results/local/three_wheeler_fixed_reserve_20261212/predictions.local.json results/local/advisory_urban_v3 --extra-fit datasets/indian_advisory_night_fit_v1 --gps ~/.cache/huggingface/hub/datasets--thirdeyelabs--indian-road-dataset/snapshots/f9e0a43dcb47c92afd1209de5a35cd5af19438f4/gps/gps_tracks.json --natural --urban --rescore
python3 -m scripts.evaluation.advisory_midpoint --rescore
python3 -m scripts.evaluation.advisory_agreement
python3 -m scripts.evaluation.compare_advisory_targets results/local/advisory_natural_v2 results/local/advisory_urban_v3 --earlier results/local/advisory_night_fit_v1
python3 -m scripts.evaluation.compare_advisory_targets results/local/advisory_natural_v2 results/local/advisory_midpoint_v3 --earlier results/local/advisory_night_fit_v1
python3 -m scripts.evaluation.compare_advisory_targets results/local/advisory_natural_v2 results/local/advisory_agreement_v3 --earlier results/local/advisory_night_fit_v1
```
