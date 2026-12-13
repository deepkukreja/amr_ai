# Natural occlusions and night negatives, 13 December 2026

**Retain COCO YOLO26s.** The candidate reduced false alarms on 46 previously scored development clips. It retained every earlier night match, lost one day match and gained none. All 298 COCO car, truck and bus proposals remained identical. The advisory stays separate from primary classes and independent obstacle geometry. No fresh promotion holdout was used.

| Lighting | Clips | Targets | Previous TP / FP | Current TP / misses / FP | Kept / lost / gained |
|---|---:|---:|---:|---:|---:|
| Day | 25 | 15 | 10 / 13 | 9 / 6 / 9 | 9 / 1 / 0 |
| Night | 21 | 15 | 9 / 10 | 9 / 6 / 8 | 9 / 0 / 0 |
| Total | 46 | 30 | 19 / 23 | 18 / 12 / 17 | 18 / 1 / 0 |

Precision rose from 45.2% to 51.4%. Recall fell from 63.3% to 60.0%. The lost target was in the December 6 day subset. Matching uses the same labeled object index per frame after greedy IoU 0.50 matching. The original size and ignore rules apply to false positives. [Paired changes](../results/research/20261213/advisory_natural_paired_v2.json) and [full per-class receipt](../results/research/20261213/advisory_natural_v2.json) include both development sets. Other classes remain outside this comparison.

## Data and limits

[ThirdEye Labs Indian Road Driving Dataset](https://huggingface.co/datasets/thirdeyelabs/indian-road-dataset), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), revision f9e0a43dcb47c92afd1209de5a35cd5af19438f4. Reviewed publisher crops, excluding glare, pavement and unclear fragments. Three nominations failed sampled route checks. The 12 training additions were three naturally obscured three-wheelers (two day and one dusk), another night view from one existing training clip, and eight cars (three night and five day). No new independent nighttime three-wheeler was confirmed. Training used 44 real crops from 43 clips, including 14 three-wheeler crops. No synthetic edge views were used. Real occlusion performance has no separate labeled denominator.

The unchanged 13 tuning crops selected 0.85 versus 0.70 for the [previous fit](advisory_night_fit_20261213.md). Training data, augmentation and threshold changed together. The isolated negative diagnostic used reviewed car crops separate from fit and tuning by file, clip, sampled GPS and time. Both heads accepted zero of two daytime cars and zero of one night car as three-wheelers. This small crop check offers no evidence of a difference. Historical GPS coverage remains partial. The current fit and tuning passed both development split checks. CUDA only, no CPU or export parity claim.

## Verification

Run from the checkout with the pinned private data and saved outputs. The first command verifies the fit inputs, both saved development scores and negative decisions without model inference. The second rebuilds the target comparison. Use 5dfca79 for the prior evaluator source hash.

```bash
.venv/bin/python -m scripts.evaluation.evaluate_three_wheeler_advisories datasets/indian_three_wheeler_promotion_v1/freeze.json datasets/indian_three_wheeler_followup_freeze_v1/freeze.json results/local/three_wheeler_promotion_v1_reference/predictions.local.json results/local/three_wheeler_fixed_reserve_20261212/predictions.local.json results/local/advisory_natural_v2 --extra-fit datasets/indian_advisory_night_fit_v1 --gps ~/.cache/huggingface/hub/datasets--thirdeyelabs--indian-road-dataset/snapshots/f9e0a43dcb47c92afd1209de5a35cd5af19438f4/gps/gps_tracks.json --natural --rescore
python3 -m scripts.evaluation.compare_advisory_targets results/local/advisory_night_fit_v1 results/local/advisory_natural_v2
```

The [promotion requirements](three_wheeler_advisory_development_20261212.md#evidence-for-a-promotion-decision) remain unmet. Seek more independently reviewed night positives and difficult negative vehicles before using any new reserve.
