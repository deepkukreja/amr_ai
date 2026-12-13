# Three-wheeler training expansion, 13 December 2026

**Retain COCO YOLO26s.** This advisory head recovered six additional matches in aggregate versus the [previous advisory](three_wheeler_advisory_development_20261212.md) but added 17 false positives. Both sets are consumed development regressions. No new holdout was scored. The earlier relabeling head achieved the same 19 matches with 11 false positives but changed primary labels.

| Lighting | Clips | Targets | Previous TP / FP | New TP / misses / FP | New precision |
|---|---:|---:|---:|---:|---:|
| Day | 25 | 15 | 7 / 3 | 10 / 5 / 13 | 43.5% |
| Night | 21 | 15 | 6 / 3 | 9 / 6 / 10 | 47.4% |
| Combined | 46 | 30 | 13 / 6 | 19 / 11 / 23 | 45.2% |

All 298 scored car, truck and bus proposals remained identical. Three duplicate advisories were suppressed at IoU 0.85. The [aggregate receipt](../results/research/20261213/advisory_night_fit_v1.json) contains per-class counts, ignore rules, settings, timings and fingerprints. Only these four vehicle classes were evaluated. Class-free obstacle geometry stays independent. The fit used CUDA on a laptop RTX 4060. CPU and export parity are untested.

## Training and limitations

[ThirdEye Labs Indian Road Driving Dataset](https://huggingface.co/datasets/thirdeyelabs/indian-road-dataset), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), revision f9e0a43dcb47c92afd1209de5a35cd5af19438f4. Reviewed publisher proposals visually and retained one crop per nominated clip. Five of ten shortlisted crops conflicted with earlier data. Added three night and two daytime crops to the original 27. For each of the 32 examples, trained on the full crop and two versions missing 20% on either side, yielding 96 views. This simulates edge truncation. Natural occlusion performance remains unmeasured. The 13 unchanged tuning crops selected 0.70. Changes to data, augmentation and cutoff were evaluated together.

The current fit, tuning and both development comparisons passed file, clip, 150 m sampled route and 120 s interval checks. The additional audit compares the ten nominations against both 2701a19 detector manifests and its four consumed evaluation sets by clip, recorded source or image SHA-256 and available GPS. It excludes known overlaps. The six historical manifests have 3 to 18 clips each with fewer than five GPS points. Those comparisons remain unverified for route and time and cannot support promotion. Exact hashes cannot rule out re-encoded copies. Overlap counts are per nomination and can overlap across reasons.

## Offline reproduction

From the checkout with the private inputs present, choose a new output filename. The split check verifies the published pins and injects a duplicate control without scoring any frames.

```bash
python3 -m scripts.evaluation.verify_advisory_split results/local/advisory_night_fit_v1/split-check.local.json
.venv/bin/python -m scripts.evaluation.evaluate_three_wheeler_advisories datasets/indian_three_wheeler_promotion_v1/freeze.json datasets/indian_three_wheeler_followup_freeze_v1/freeze.json results/local/three_wheeler_promotion_v1_reference/predictions.local.json results/local/three_wheeler_fixed_reserve_20261212/predictions.local.json results/local/advisory_night_fit_v1 --extra-fit datasets/indian_advisory_night_fit_v1 --gps ~/.cache/huggingface/hub/datasets--thirdeyelabs--indian-road-dataset/snapshots/f9e0a43dcb47c92afd1209de5a35cd5af19438f4/gps/gps_tracks.json --rescore
```

The second command uses saved development predictions. Use commit 07ff35c to reproduce the earlier evaluator's source hash. Next, collect independently reviewed night negatives and naturally obscured vehicles in training-only scenes. Keep the [fresh promotion gate](three_wheeler_advisory_development_20261212.md#evidence-for-a-promotion-decision) unchanged.
