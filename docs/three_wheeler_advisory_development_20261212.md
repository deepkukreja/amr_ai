# Three-wheeler advisory development check

12 December 2026

**Retain COCO YOLO26s.** The new add-on preserved all 298 scored-class COCO proposals across both development sets, including their labels, confidences, order and image coordinates. It produced fewer three-wheeler false positives and fewer correct three-wheeler matches than the previous relabeling head. Both data sets had already been scored and informed the design. [December 6 promotion comparison](three_wheeler_promotion_20261206.md) · [December 12 fixed-head comparison](three_wheeler_fixed_reserve_20261212.md)

The expanded fit uses 27 reviewed crops, including five three-wheelers, eleven cars and eleven trucks. The 13 separate tuning crops have four three-wheelers, four cars and five trucks. The existing cutoff rule selected 0.60 and accepted four tuning targets with zero accepted car or truck crops. The run used the existing layer-9 crop embeddings and seeded linear fit. It reused the pinned COCO proposals. Each advisory refers to a specific proposal and carries its own classifier score. Overlapping three-wheeler advisories at IoU 0.85 or higher compete on that score.

## Development results

| Scored set | Lighting | Target labels | Previous matched / false positives | Previous precision | New matched / false positives | New precision |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| December 6, 22 clips | Day | 10 | 6 / 3 | 66.7% | 3 / 3 | 50.0% |
| December 6, 22 clips | Night | 9 | 5 / 3 | 62.5% | 4 / 2 | 66.7% |
| December 11, 24 clips | Day | 5 | 4 / 4 | 50.0% | 4 / 0 | 100.0% |
| December 11, 24 clips | Night | 6 | 4 / 1 | 80.0% | 2 / 1 | 66.7% |
| Combined | All | 30 | 19 / 11 | 63.3% | 13 / 6 | 68.4% |

Counts use the same one-to-one IoU 0.50 scorer, 6% minimum height for unmatched predictions, and class-specific ignore regions. Before duplicate suppression, the expanded head matched 13/30 with eight false positives. The duplicate rule removed one false positive from each set and held target matches at 13. Two remaining false positives overlapped reviewed non-target objects on the December 6 day clips.

| Scored set | Verified car boxes | Verified truck boxes | Verified bus boxes |
| --- | ---: | ---: | ---: |
| December 6 | 88 | 28 | 20 |
| December 11 | 120 | 28 | 14 |

Rescoring verifies exact equality of every primary prediction against the pinned COCO record, including scores and coordinates. The original car, truck and bus metrics reproduced by condition. These counts are camera proposals. Downstream class-free range and occupancy retain their independent sources and timestamps.

## Evidence for a promotion decision

Use a fresh, visually reviewed day/night holdout with sealed labels and input hashes before scoring. Audit it against the actual fit and tuning records by source file, clip, sampled route and capture interval. Keep previously scored development clips available for regression. Include confirmed car, truck, bus and three-wheeler instances plus overlapping vehicles, edge truncation, glare and negative scenes. The existing gate requires at least five reviewed instances of each scoped class overall, at least three target-positive clips, at least one target match, zero counted target false positives and baseline car, truck and bus matches and false positives preserved by condition. The present research candidate still produced target false positives and lost target recall. The single reviewed night bus in the December 11 set gives limited support for a night-bus claim. [Promotion gate](three_wheeler_promotion_20261206.md)

## Reproduce the receipt

The published JSON binds both review bundles, source predictions, the new weights, the evaluator and both locally saved advisory records by SHA-256. It records the fit parameters, threshold, overlap rule, device, environment and all class counts. The local source imagery, locations, prediction geometry and weights remain in the project workspace. The run receipt records a repair to the trailing newline in each saved prediction file. The prediction values and scores were preserved. The command below recomputes both development comparisons from the saved records with no inference. [Aggregate receipt](../results/research/20261212/three_wheeler_advisory_development_v1.json)

```bash
python3 -m scripts.evaluation.evaluate_three_wheeler_advisories \
  datasets/indian_three_wheeler_promotion_v1/freeze.json \
  datasets/indian_three_wheeler_followup_freeze_v1/freeze.json \
  results/local/three_wheeler_promotion_v1_reference/predictions.local.json \
  results/local/three_wheeler_fixed_reserve_20261212/predictions.local.json \
  results/local/three_wheeler_advisory_20261212 --rescore
```
